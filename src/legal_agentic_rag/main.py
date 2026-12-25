from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import lru_cache
import json
import logging
import os
from pathlib import Path
import secrets
import threading
from typing import Annotated, Any, Literal

import anthropic
from fastapi import Depends, FastAPI, Header, HTTPException, Path as PathParam, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import APIError, OpenAI
from pydantic import BaseModel, Field

from legal_agentic_rag import llm
from legal_agentic_rag.articles import lookup_articles
from legal_agentic_rag.audit import AuditLog
from legal_agentic_rag.calculators import calculate
from legal_agentic_rag.case import Case, advance, classify_issue, extract_facts
from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.config import Settings, get_settings
from legal_agentic_rag.contract import check_contract
from legal_agentic_rag.crisis import crisis_notices
from legal_agentic_rag import forms, upload
from legal_agentic_rag.graph import KnowledgeGraph
from legal_agentic_rag.masking import mask
from legal_agentic_rag.orchestrator import LegalOrchestrator
from legal_agentic_rag.precedent_citations import PrecedentCitations
from legal_agentic_rag.precedents import lookup_precedent
from legal_agentic_rag.rate_limit import RateLimiter
from legal_agentic_rag.summarize import summarize


# Embedding size of text-embedding-3-small, for the warm-up search.
WARM_UP_DIMENSIONS = 1536
EMBEDDING_TIMEOUT_SECONDS = 30.0


def warm_up() -> None:
    """Open the services and run one search per source group, so the first question
    does not pay for it: with the vectors on disk the first search took 9.4 s against
    1.6-2.5 s after (2026-11-04 analysis, 2.6). No OpenAI call is made. Off with
    WARM_UP_ON_START=false; any failure is logged and the API still starts."""
    try:
        _, orchestrator, _ = _services()
        store = orchestrator.vector_store
        vector = [1.0] + [0.0] * (WARM_UP_DIMENSIONS - 1)
        for authority_types in ("statute",), ("precedent",), ("administrative_rule",), ("ordinance",):
            store.search_by_vector(vector, 3, authority_types)
        logger.info("Warm-up search done")
    except Exception as error:  # a missing key or index: the request will say so
        logger.info("Warm-up skipped: %s", type(error).__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if os.getenv("WARM_UP_ON_START", "true").lower() in {"1", "true", "yes"}:
        threading.Thread(target=warm_up, name="warm-up", daemon=True).start()
    yield


app = FastAPI(
    title="Legal Agentic RAG",
    description="Trust-aware search over Korean legal documents.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().web_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Admin-API-Key"],
)
logger = logging.getLogger(__name__)
# A failed embedding (OpenAI) or text model call (Claude), or a refusal from both Claude models.
UPSTREAM_ERRORS = (APIError, anthropic.APIError, llm.Refused)


# The place the person set on screen ("광주광역시 북구"): a local question that names
# none is searched in that government's ordinances (regions.region_keys).
Home = Field(default=None, max_length=40)


# The text of the documents the person attached (read in the browser or by POST
# /document/read) and how many files it came from. Used as facts in the answer and never
# kept: the audit log gets the length and the file count only (D-68).
Document = Field(default=None, max_length=upload.MAX_DOCUMENT_CHARS)
DocumentFiles = Field(default=0, ge=0, le=upload.MAX_FILES)


class QueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    home: str | None = Home
    document: str | None = Document
    document_files: int = DocumentFiles


class CaseRequest(BaseModel):
    # Empty when the person only picked answers on screen or chose to skip.
    message: str = Field(default="", max_length=4000)
    # The case as the screen last received it; None for a new conversation.
    case: dict[str, Any] | None = None
    # Fact id -> value picked on screen ("start_date": "2026-07-01").
    answers: dict[str, Annotated[str, Field(max_length=200)]] | None = Field(default=None, max_length=40)
    # Answer now with the facts known so far.
    skip: bool = False
    top_k: int = Field(default=5, ge=1, le=20)
    home: str | None = Home
    document: str | None = Document
    document_files: int = DocumentFiles


class FeedbackRequest(BaseModel):
    audit_id: str = Field(min_length=1, max_length=64)
    rating: Literal["good", "bad"]
    reason: str = Field(default="", max_length=1000)


@lru_cache(maxsize=1)
def _lookup() -> tuple[ChunkStore, KnowledgeGraph]:
    """Chunk store and graph: enough for article lookup, no OpenAI or Qdrant needed."""
    settings = get_settings()
    if not settings.chunk_store_path.is_file():
        raise HTTPException(
            status_code=503, detail=f"Chunk store is not built: {settings.chunk_store_path.name}"
        )
    if not settings.graph_path.is_file():
        raise HTTPException(
            status_code=503,
            detail=f"Knowledge graph is not built: {settings.graph_path.name}",
        )
    return ChunkStore(settings.chunk_store_path, settings.article_dates_path), KnowledgeGraph.load(settings.graph_path)


@lru_cache(maxsize=1)
def _services() -> tuple[Settings, LegalOrchestrator, AuditLog]:
    settings = get_settings()
    if not settings.openai_api_key:
        raise HTTPException(
            status_code=503, detail="OPENAI_API_KEY is required for query service (embeddings)"
        )
    if not (settings.anthropic_api_key or llm.has_key()):
        raise HTTPException(status_code=503, detail=f"{llm.key_variable()} is required for query service")
    vector_status = _vector_index_status(settings)
    if not vector_status["ready"]:
        raise HTTPException(status_code=503, detail=vector_status["detail"])
    # OpenAI only embeds; every text model call goes to Claude.
    # One question is embedded in well under a second; the SDK's default waits ten minutes.
    embedder = OpenAI(api_key=settings.openai_api_key, timeout=EMBEDDING_TIMEOUT_SECONDS)
    chunk_store, graph = _lookup()
    orchestrator = LegalOrchestrator(
        settings,
        llm.make_client(settings.anthropic_api_key),
        _vector_store(settings, embedder, chunk_store),
        graph,
        chunk_store,
    )
    return settings, orchestrator, _audit()


@lru_cache(maxsize=1)
def _audit() -> AuditLog:
    settings = get_settings()
    return AuditLog(settings.audit_db_path, settings.audit_retention_days)


@lru_cache(maxsize=1)
def _rate_limiter() -> RateLimiter:
    return RateLimiter(get_settings().query_rate_limit)


def _rate_limit(request: Request) -> None:
    """The endpoints that call a paid model; off unless QUERY_RATE_LIMIT_PER_MINUTE is set."""
    client = request.client.host if request.client else "unknown"
    if not _rate_limiter().allow(client):
        raise HTTPException(
            status_code=429,
            detail="Too many requests; try again in a minute",
            headers={"Retry-After": "60"},
        )


@lru_cache(maxsize=4)
def _status_client(url: str):
    """One HTTP client for health checks instead of a new one per call."""
    from qdrant_client import QdrantClient

    return QdrantClient(url=url, timeout=5)


def _vector_store(settings: Settings, client: OpenAI, chunk_store: ChunkStore):
    from qdrant_client import QdrantClient

    from legal_agentic_rag.qdrant_store import QdrantVectorStore

    return QdrantVectorStore(
        QdrantClient(url=settings.qdrant_url, prefer_grpc=True),
        settings.qdrant_collection,
        chunk_store,
        settings.embedding_model,
        client,
    )


def _vector_index_status(settings: Settings) -> dict[str, Any]:
    if not settings.chunk_store_path.is_file():
        return {"backend": "qdrant", "ready": False,
                "detail": f"Chunk store is not built: {settings.chunk_store_path.name}"}
    try:
        info = _status_client(settings.qdrant_url).get_collection(settings.qdrant_collection)
    except Exception as error:  # server down or collection missing
        return {"backend": "qdrant", "ready": False,
                "detail": f"Qdrant collection unavailable: {type(error).__name__}"}
    return {
        "backend": "qdrant",
        "ready": True,
        "detail": "",
        "points": info.points_count,
        # "green" once HNSW and quantization finished building; "yellow" while optimizing.
        "collection_status": str(info.status.value),
    }


def _admin_auth(x_admin_api_key: str | None = Header(default=None)) -> None:
    expected = get_settings().admin_api_key
    if not expected:
        raise HTTPException(
            status_code=503, detail="ADMIN_API_KEY is not configured"
        )
    # Compared as bytes: compare_digest raises on a non-ASCII str, which was a 500.
    if x_admin_api_key is None or not secrets.compare_digest(x_admin_api_key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid admin API key")


@app.get("/health")
def health() -> dict[str, Any]:
    settings = get_settings()
    return {
        "status": "ok",
        "graph_ready": settings.graph_path.is_file(),
        "vector_index": _vector_index_status(settings),
        "openai_configured": bool(settings.openai_api_key),
    }


def _answer(
    orchestrator: LegalOrchestrator,
    audit: AuditLog,
    question: str,
    top_k: int,
    facts: list[str] | None = None,
    articles: list[str] | None = None,
    home: str | None = None,
    attached: "Attached | None" = None,
) -> dict[str, Any]:
    try:
        # Only a question with a document passes the keyword, so an orchestrator written
        # before documents keeps working.
        extra = {"document": attached.text} if attached else {}
        result = orchestrator.query(question, top_k, facts, articles, home, **extra)
    except UPSTREAM_ERRORS as error:
        _record_failure(audit, question, error, attached)
        raise HTTPException(
            status_code=502, detail="Upstream model request failed"
        ) from error
    except HTTPException:
        raise
    except Exception as error:
        # The search index down, a broken store: these left a bare 500 and no audit row.
        logger.exception("Answer failed")
        _record_failure(audit, question, error, attached)
        raise HTTPException(status_code=503, detail="Answer service unavailable") from error
    return _record(audit, question, result, attached)


@dataclass(frozen=True)
class Attached:
    """The document of one question: its masked text, which goes to the answer prompt
    only, and what may be recorded about it."""

    text: str
    files: int
    lease: bool

    def info(self) -> dict[str, Any]:
        return {"chars": len(self.text), "files": self.files, "lease": self.lease}


def _attached(document: str | None, files: int) -> Attached | None:
    """The request's document, masked and capped; None when there is none (D-68)."""
    prepared = upload.prepare(document or "")
    if not prepared.text:
        return None
    return Attached(text=prepared.text, files=max(files, 1), lease=upload.looks_like_lease(prepared.text))


def _record(audit: AuditLog, question: str, result: dict[str, Any], attached: Attached | None = None) -> dict[str, Any]:
    stored = result
    trajectory = result["trajectory"]
    if attached:
        # The screen learns the length and whether it is a lease (to offer the contract
        # check). The audit log gets that too, but not the answer, which may quote the
        # document: the document is never kept (D-68).
        result["document"] = attached.info()
        trajectory = [*trajectory, {"step": "document_attached", "chars": len(attached.text), "files": attached.files}]
        stored = {**result, "answer": DOCUMENT_ANSWER_NOT_KEPT}
    # The id lets the screen send feedback on this answer (POST /feedback).
    result["audit_id"] = audit.record(
        question=question,
        status=result["status"],
        trust_score=result["trust"]["trust_score"],
        trajectory=trajectory,
        response=stored,
    )
    return result


DOCUMENT_ANSWER_NOT_KEPT = "(올린 문서가 있는 질문의 답변은 기록하지 않음)"


def _record_failure(audit: AuditLog, question: str, error: Exception, attached: Attached | None = None) -> None:
    logger.warning("Model request failed: %s", type(error).__name__)
    trajectory: list[dict[str, Any]] = [{"step": "query_failed", "error_type": type(error).__name__}]
    if attached:
        trajectory.append({"step": "document_attached", "chars": len(attached.text), "files": attached.files})
    audit.record(
        question=question,
        status="FAILED",
        trust_score=0.0,
        trajectory=trajectory,
        response={"error": "Upstream model request failed"},
    )


@app.post("/query", dependencies=[Depends(_rate_limit)])
def query(request: QueryRequest) -> dict[str, Any]:
    _, orchestrator, audit = _services()
    result = _answer(
        orchestrator, audit, request.question, request.top_k, home=request.home,
        attached=_attached(request.document, request.document_files),
    )
    return {**result, "crisis": crisis_notices(request.question)}


@app.post("/case", dependencies=[Depends(_rate_limit)])
def case_turn(request: CaseRequest) -> dict[str, Any]:
    """One turn of a conversation about the person's own case: either the facts
    still needed to answer ({"action": "ask", "questions": [...]}) or an answer
    ({"action": "answer", "result": <as /query>}). The screen keeps "case" and sends
    it back. The server keeps no case; the audit log keeps the question and answer
    like any other query (AUDIT_RETENTION_DAYS limits how long)."""
    case = Case.from_dict(request.case)
    # Without an open case (none, unreadable or already answered) the message is the question.
    if (case is None or case.answered) and len(request.message.strip()) < 2:
        raise HTTPException(status_code=422, detail="message is required to start a case")
    settings, orchestrator, audit = _services()
    attached = _attached(request.document, request.document_files)
    turn = advance(
        request.message,
        request.case,
        request.answers,
        request.skip,
        extract=lambda message, issue: extract_facts(message, issue, orchestrator.client, settings.chat_model),
        answer=lambda question, facts, articles: _answer(
            orchestrator, audit, question, request.top_k, facts, articles, request.home, attached
        ),
        classify=lambda message: classify_issue(message, orchestrator.client, settings.chat_model),
        home=request.home,
    )
    return {**turn, "crisis": _crisis(request.message, case)}


def _crisis(message: str, case: Case | None) -> list[dict[str, Any]]:
    """Emergency contacts (crisis.py) for this message or the case's first one, so they
    stay on screen while the person answers the case's questions."""
    return crisis_notices(message, case.question if case is not None else None)


def _event(name: str, data: Any) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/case/stream", dependencies=[Depends(_rate_limit)])
def case_turn_stream(request: CaseRequest) -> StreamingResponse:
    """POST /case as server-sent events, so the screen is not blank while an answer
    is written. "ask" when facts are needed. Otherwise "plan" at once (the case, the
    rules' diagnosis and steps, document drafts: all computed in code), "stage" as each
    step of the answer finishes, then "result" (as /query) or "error"."""
    case = Case.from_dict(request.case)
    if (case is None or case.answered) and len(request.message.strip()) < 2:
        raise HTTPException(status_code=422, detail="message is required to start a case")
    settings, orchestrator, audit = _services()
    attached = _attached(request.document, request.document_files)
    pending: dict[str, Any] = {}

    def defer(question: str, facts: list[str], articles: list[str]) -> None:
        pending.update(question=question, facts=facts, articles=articles)

    turn = advance(
        request.message,
        request.case,
        request.answers,
        request.skip,
        extract=lambda message, issue: extract_facts(message, issue, orchestrator.client, settings.chat_model),
        answer=defer,
        classify=lambda message: classify_issue(message, orchestrator.client, settings.chat_model),
        home=request.home,
    )

    crisis = _crisis(request.message, case)

    def events():
        if turn["action"] == "ask":
            yield _event("ask", {**turn, "crisis": crisis})
            return
        yield _event("plan", {**{key: turn.get(key) for key in ("case", "plan", "documents", "scope", "guide", "wants")}, "crisis": crisis})
        try:
            for name, data in orchestrator.query_events(
                pending["question"], request.top_k, pending["facts"], pending["articles"], request.home,
                **({"document": attached.text} if attached else {}),
            ):
                if name == "stage":
                    yield _event("stage", {"step": data})
                else:
                    yield _event("result", _record(audit, pending["question"], data, attached))
        except UPSTREAM_ERRORS as error:
            _record_failure(audit, pending["question"], error, attached)
            yield _event("error", {"detail": "Upstream model request failed"})
        except Exception as error:
            # The 200 and its headers are already sent: an uncaught error here only cuts
            # the connection, which the browser shows as a bare "network error".
            logger.exception("Case answer failed")
            _record_failure(audit, pending["question"], error, attached)
            yield _event("error", {"detail": "Answer failed"})

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


class SummaryRequest(BaseModel):
    answer: str = Field(min_length=2, max_length=20000)
    question: str = Field(default="", max_length=4000)


@app.post("/summarize", dependencies=[Depends(_rate_limit)])
def summarize_answer(request: SummaryRequest) -> dict[str, Any]:
    """A plain-language summary of an answer the screen already shows (summarize.py):
    no search, nothing added. Not kept in the audit log; the answer it reads is."""
    settings, orchestrator, _ = _services()
    try:
        return summarize(orchestrator.client, settings.chat_model, request.answer, request.question)
    except UPSTREAM_ERRORS as error:
        raise HTTPException(status_code=502, detail="Upstream model request failed") from error


class DraftRequest(BaseModel):
    template: str = Field(min_length=1, max_length=40)
    fields: dict[str, str] = Field(default_factory=dict, max_length=20)


@app.get("/documents/templates")
def document_templates() -> dict[str, Any]:
    """The drafts the "문서 만들기" screen offers, each with the form it fills from."""
    return {"templates": [template.to_dict() for template in forms.TEMPLATES]}


@app.post("/documents/draft")
def document_draft(request: DraftRequest) -> dict[str, Any]:
    """One draft filled in code from the form (forms.py); no model call, nothing kept."""
    if request.template not in forms.TEMPLATES_BY_ID:
        raise HTTPException(status_code=404, detail="Unknown template")
    try:
        return {"document": forms.draft(request.template, request.fields).to_dict()}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


class ContractRequest(BaseModel):
    text: str = Field(min_length=20, max_length=30000)


@lru_cache(maxsize=1)
def _claude() -> Any:
    """The Claude client alone, for work that needs no search (the contract check)."""
    settings = get_settings()
    if not (settings.anthropic_api_key or llm.has_key()):
        raise HTTPException(status_code=503, detail=f"{llm.key_variable()} is required for the contract check")
    return llm.make_client(settings.anthropic_api_key)


def _chunk_store_or_none() -> ChunkStore | None:
    """The articles a finding rests on are shown from the chunk store when it is built;
    without it the check still runs and names them."""
    try:
        return _lookup()[0]
    except HTTPException:
        return None


@app.post("/contract/check", dependencies=[Depends(_rate_limit)])
def contract_check(request: ContractRequest) -> dict[str, Any]:
    """A housing lease contract read for the terms contract.py checks. The contract is
    sent to the model with personal numbers hidden and is not kept, in the audit log
    or anywhere else: it holds names, addresses and amounts."""
    settings = get_settings()
    try:
        return check_contract(request.text, _claude(), settings.chat_model, _chunk_store_or_none())
    except ValueError as error:
        raise HTTPException(status_code=422, detail="계약서 조항을 찾지 못했어요") from error
    except UPSTREAM_ERRORS as error:
        raise HTTPException(status_code=502, detail="Upstream model request failed") from error


class ImagePage(BaseModel):
    media_type: str = Field(max_length=20)
    # base64 of at most upload.MAX_IMAGE_BYTES (4/3 as long as the bytes)
    data: str = Field(min_length=4, max_length=upload.MAX_IMAGE_BYTES * 4 // 3 + 8)


class ReadRequest(BaseModel):
    images: list[ImagePage] = Field(min_length=1, max_length=upload.MAX_IMAGES)


@app.post("/document/read", dependencies=[Depends(_rate_limit)])
def document_read(request: ReadRequest) -> dict[str, Any]:
    """The text of photos or scanned pages of a document (llm.read_image, Claude's
    vision), personal numbers hidden and capped at upload.MAX_DOCUMENT_CHARS. The images
    and the text are not kept, logged or audited (D-68)."""
    try:
        prepared = upload.read_images(_claude(), get_settings().chat_model, [(page.media_type, page.data) for page in request.images])
    except upload.InvalidImage as error:
        raise HTTPException(status_code=422, detail="Unreadable image") from error
    except UPSTREAM_ERRORS as error:
        raise HTTPException(status_code=502, detail="Upstream model request failed") from error
    return {"text": prepared.text, "truncated": prepared.truncated}


class CalculateRequest(BaseModel):
    kind: str = Field(pattern="^(notice_pay|severance|court_fee|late_interest)$")
    monthly_wage: int = Field(default=0, ge=0, le=1_000_000_000)
    start_date: str | None = None
    end_date: str | None = None
    claim_amount: int | None = Field(default=None, gt=0, le=1_000_000_000_000)
    procedure: str = Field(default="payment_order", pattern="^(payment_order|complaint)$")
    e_filing: bool = False
    principal: int | None = Field(default=None, gt=0, le=1_000_000_000_000)
    commercial: bool = False
    agreed_rate: float | None = Field(default=None, gt=0, le=1000)
    service_date: str | None = None


@app.post("/calculate")
def calculate_amount(request: CalculateRequest) -> dict[str, Any]:
    """An amount worked out by code (calculators.py): notice pay, severance pay, court
    stamp fee or late-payment interest, for a step on screen whose amount was not known
    when the answer was written."""
    try:
        amount = calculate(
            request.kind,
            request.monthly_wage,
            request.start_date,
            request.end_date,
            claim_amount=request.claim_amount,
            procedure=request.procedure,
            e_filing=request.e_filing,
            principal=request.principal,
            commercial=request.commercial,
            agreed_rate=request.agreed_rate,
            service_date=request.service_date,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail="dates must be YYYY-MM-DD") from error
    return {"amount": amount.to_dict() if amount else None}


@app.get("/meta")
def meta() -> dict[str, Any]:
    """What is searched: documents per source type and how current the data is."""
    chunk_store, _ = _lookup()
    sources = chunk_store.stats()
    return {
        "documents": sum(row["documents"] for row in sources) if sources else None,
        "latest_effective_date": max(
            (row["latest_effective_date"] for row in sources if row["latest_effective_date"]),
            default=None,
        ),
        "built_at": sources[0]["built_at"] if sources else None,
        "sources": [
            {key: row[key] for key in ("authority_type", "documents", "chunks", "latest_effective_date")}
            for row in sources
        ],
    }


@app.get("/articles")
def articles(
    q: str | None = Query(default=None, max_length=200),
    title: str | None = Query(default=None, max_length=200),
    article: str | None = Query(default=None, max_length=20),
) -> dict[str, Any]:
    """Look up articles by "민법 제750조", "민법 750조" or "민법 750" (q), or title + article."""
    query = q or (f"{title} {article}" if title and article else None)
    if not query or not query.strip():
        raise HTTPException(status_code=422, detail="Give q, or both title and article")
    chunk_store, graph = _lookup()
    return lookup_articles(query, graph, chunk_store)


@lru_cache(maxsize=1)
def _precedent_citations() -> PrecedentCitations | None:
    """The citation index (D-69); None until scripts/build_precedent_citations.py has run."""
    return PrecedentCitations.load(get_settings().precedent_citations_path)


def _vector_client_or_none() -> Any:
    """Qdrant for the "비슷한 판례" list only; the precedent view works without it."""
    try:
        return _status_client(get_settings().qdrant_url)
    except Exception:
        return None


def _precedent(document_id: str | None, case_number: str | None) -> dict[str, Any]:
    settings = get_settings()
    chunk_store, graph = _lookup()
    view = lookup_precedent(
        chunk_store, graph, _precedent_citations(), document_id, case_number,
        settings.raw_markdown_dir, _vector_client_or_none(), settings.qdrant_collection,
    )
    if view is None:
        raise HTTPException(status_code=404, detail="Precedent not found")
    return view


@app.get("/precedents")
def precedent_by_case_number(case_number: str = Query(min_length=4, max_length=30)) -> dict[str, Any]:
    """A precedent by its case number ("2019다12345"), the newest decision if several share it."""
    return _precedent(None, case_number)


@app.get("/precedents/{document_id}")
def precedent_by_id(document_id: str = PathParam(max_length=64)) -> dict[str, Any]:
    """The precedent view: the court's own summary, the ruling, who cites it, similar cases."""
    return _precedent(document_id, None)


@app.post("/feedback")
def feedback(request: FeedbackRequest) -> dict[str, Any]:
    feedback_id = _audit().record_feedback(request.audit_id, request.rating, request.reason)
    if feedback_id is None:
        raise HTTPException(status_code=404, detail="Unknown audit_id")
    return {"id": feedback_id}


@app.get("/admin/audit", dependencies=[Depends(_admin_auth)])
def recent_audit(limit: int = Query(default=50, ge=1, le=500)) -> dict[str, Any]:
    return {"events": _audit().recent(limit)}


@app.get("/admin/feedback-cases.jsonl", dependencies=[Depends(_admin_auth)])
def feedback_cases(limit: int = Query(default=1000, ge=1, le=10000)) -> Response:
    """Rated answers as JSON lines, to pick evaluation questions from: what people
    marked bad is where the agent needs work. Phone, account and resident numbers and
    e-mail addresses are hidden (masking.py); dates and amounts stay."""
    lines = [
        json.dumps(
            {
                "question": mask(event["question"]),
                "rating": event["rating"],
                "reason": mask(event["reason"] or ""),
                "status": event["status"],
                "trust_score": event["trust_score"],
                "audit_id": event["id"],
                "created_at": event["created_at"],
            },
            ensure_ascii=False,
        )
        for event in _audit().rated(limit)
    ]
    return Response(
        "".join(line + "\n" for line in lines),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="feedback-cases.jsonl"'},
    )


# The built React screen (web/dist), served at / when SERVE_WEB=true, so one address
# (a Cloudflare Tunnel for a demo) carries both screen and API. Build it with
# `npm run build:tunnel`, which makes the screen call the API on its own address.
# Mounted last: every API route above still wins.
WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
if os.getenv("SERVE_WEB", "false").lower() in {"1", "true", "yes"}:
    if (WEB_DIST / "index.html").is_file():
        app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
    else:
        logger.warning("SERVE_WEB is on but %s has no index.html; run npm run build:tunnel", WEB_DIST)
