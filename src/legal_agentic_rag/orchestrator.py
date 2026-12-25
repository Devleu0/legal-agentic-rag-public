import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from legal_agentic_rag import llm
from legal_agentic_rag.answer_check import KnownTitles, named_articles
from legal_agentic_rag.answer_writer import write_checked
from legal_agentic_rag.articles import precedent_counts
from legal_agentic_rag.citations import (
    build_citations,
    normalize_markers,
    renumber_markers,
    suggested_questions,
    user_reasons,
)
from legal_agentic_rag.config import Settings
from legal_agentic_rag.graph import KnowledgeGraph
from legal_agentic_rag.plan import contradicted_rules
from legal_agentic_rag.precedent_citations import PrecedentCitations
from legal_agentic_rag.precedents import precedent_statuses, similar_cases
from legal_agentic_rag.prompts import WEB_PROMPT, answer_prompt, strip_internal_marks
from legal_agentic_rag.reasons import UNSURE, developer_reason
from legal_agentic_rag.regions import (
    fix_place_typos,
    named_agencies,
    ordinance_office,
    region_keys,
    region_of,
    support_question,
)
from legal_agentic_rag.retrieval import Retrieval, find_named_articles, retrieve
from legal_agentic_rag.rewrite import Interpretation, interpret
from legal_agentic_rag.verify import Verification, verify
from legal_agentic_rag.trust import NOT_VERIFIED_CAP, TrustAssessment, assess_trust


class AgentState(TypedDict, total=False):
    question: str
    top_k: int
    # Facts the person confirmed about their case ("입사일: 2026-07-01"), from case.py.
    facts: list[str]
    # Articles the case's issue is decided by, searched like the rewording's guesses.
    articles: list[str]
    # The place the person set on screen ("광주광역시 북구"), for local questions that name none.
    home: str | None
    # The text the person uploaded, masked (upload.prepare): facts for the answer, never a source (D-68).
    document: str | None
    # Ordinance folders the search kept to (regions.region_keys).
    regions: list[str]
    vector_results: list[dict[str, Any]]
    graph_results: list[dict[str, Any]]
    article_results: list[dict[str, Any]]
    guessed_results: list[dict[str, Any]]
    scoped_results: list[dict[str, Any]]
    title_results: list[dict[str, Any]]
    reworded_results: list[dict[str, Any]]
    web_results: list[dict[str, Any]]
    unknown_laws: list[str]
    interpretation: dict[str, Any] | None
    verification: dict[str, Any] | None
    article_check: dict[str, Any] | None
    rule_check: dict[str, Any] | None
    number_check: dict[str, Any] | None
    assessment: TrustAssessment
    trajectory: list[dict[str, Any]]
    web_attempted: bool
    answer: str
    status: str
    reasons: list[str]


# Articles taken from one web search; it names the main article and a few related ones.
MAX_WEB_ARTICLES = 5
logger = logging.getLogger(__name__)
# Sources the answer model is given besides the confirmed ones, when settings say nothing.
DEFAULT_EXTRA_SOURCES = 4


def select_sources(
    sources: list[dict[str, Any]],
    supporting: list[str] | None,
    extra: int = DEFAULT_EXTRA_SOURCES,
    also: list[str] | None = None,
) -> list[dict[str, Any]]:
    """The sources the answer is written from: those the reader confirmed, then the
    first `extra` others in the order they are numbered on screen (named, guessed,
    search hits ...). Given every source (15-50, 3k-13k tokens), the answer pulled in
    unrelated material: 취업규칙 and 중대재해처벌법 for a question on something else,
    "경매" for a second-hand sale (2026-11-04 analysis, 2.4). With nothing confirmed,
    the first `extra` sources alone. also are given besides (the precedents closest to the
    rewording): 13 of 15 KLAC answers graded 1-3 with their statute confirmed lacked the
    precedent KLAC's conclusion rests on, and hedged without it."""
    confirmed = set(supporting or [])
    chosen = [source for source in sources if source["id"] in confirmed]
    others = [source for source in sources if source["id"] not in confirmed]
    chosen.extend(others[:extra])
    picked = {source["id"] for source in chosen}
    chosen.extend(source for source in sources if source["id"] in set(also or []) - picked)
    order = {source["id"]: index for index, source in enumerate(sources)}
    return sorted(chosen, key=lambda source: order[source["id"]])


class LegalOrchestrator:
    def __init__(
        self,
        settings: Settings,
        client: Any,
        vector_store: Any,
        knowledge_graph: KnowledgeGraph,
        chunk_store: Any = None,
    ):
        """client: the Anthropic client (llm.make_client) for every text model call; the
        vector store (qdrant_store.QdrantVectorStore) keeps its own OpenAI client for embeddings."""
        self.settings = settings
        self.client = client
        self.vector_store = vector_store
        self.knowledge_graph = knowledge_graph
        # Without a chunk store, articles named in the question are not looked up directly.
        self.chunk_store = chunk_store
        # The OpenAI client imports its resources on first use; _retrieve embeds while
        # the rewording runs on another thread, and two first imports at the same time
        # deadlock. Import them now, on one thread (llm.make_client does the same).
        getattr(getattr(vector_store, "openai_client", None), "embeddings", None)
        self.workflow = self._build_workflow()

    def _retrieve(self, state: AgentState) -> dict[str, Any]:
        question = state["question"]
        rewrite = self.settings.question_rewrite and self.chunk_store is not None
        # The rewording and the question's embedding do not depend on each other.
        with ThreadPoolExecutor(max_workers=2) as pool:
            understood = pool.submit(interpret, question, self.client, self.settings.chat_model) if rewrite else None
            vector = self.vector_store.embed(question)
            interpretation: Interpretation | None = understood.result() if understood else None
        reworded = interpretation is not None and interpretation.query != question
        rewritten_vector = self.vector_store.embed(interpretation.query) if reworded else None
        # The laws' articles are ranked against the rewording; without one, the question.
        scope_vector = rewritten_vector if rewritten_vector is not None else vector
        guessed = list(
            dict.fromkeys(
                [*(interpretation.articles if interpretation else []), *state.get("articles", []), *self._cited_in_facts(state)]
            )
        )
        # The governments whose ordinances to search: those the question names, else the
        # place the person set on screen when the question is a local one.
        regions = region_keys(question, state.get("home"))
        retrieval = retrieve(
            question,
            lambda k, types, *where: self.vector_store.search_by_vector(vector, k, types, *where),
            self.vector_store,
            self.knowledge_graph,
            self.chunk_store,
            state.get("top_k", 5),
            rewritten=(
                (lambda k, types, *where: self.vector_store.search_by_vector(rewritten_vector, k, types, *where))
                if rewritten_vector is not None
                else None
            ),
            guessed_articles=guessed or None,
            distances=(lambda ids: self.vector_store.distances(vector, ids)) if interpretation or guessed else None,
            regions=regions,
            laws=interpretation.laws if interpretation else None,
            rewording_distances=(
                (lambda ids: self.vector_store.distances(scope_vector, ids)) if interpretation or guessed else None
            ),
        )
        trajectory = list(state.get("trajectory", []))
        trajectory.append(
            {
                "step": "dual_search",
                "regions": regions,
                "interpretation": interpretation.to_dict() if interpretation else None,
                "article_result_count": len(retrieval.article_results),
                "guessed_result_count": len(retrieval.guessed_results),
                "scoped_result_count": len(retrieval.scoped_results),
                "vector_result_count": len(retrieval.vector_results),
                "graph_result_count": len(retrieval.graph_results),
            }
        )
        return {
            "vector_results": retrieval.vector_results,
            "graph_results": retrieval.graph_results,
            "article_results": retrieval.article_results,
            "guessed_results": retrieval.guessed_results,
            "scoped_results": retrieval.scoped_results,
            "title_results": retrieval.title_results,
            "reworded_results": retrieval.reworded_results,
            "unknown_laws": retrieval.unknown_laws,
            "regions": retrieval.regions,
            "interpretation": interpretation.to_dict() if interpretation else None,
            "trajectory": trajectory,
        }

    def _cited_in_facts(self, state: AgentState) -> list[str]:
        """Articles the case's own lines cite. Code writes them, not the model: a
        deadline moved past a weekend cites 민법 제161조, which no search finds. Looked
        up with the issue's articles, they become sources, so the answer that repeats
        them is not flagged as citing an article without one (ROADMAP R2). Read as
        check_articles reads the answer."""
        named = named_articles(" ".join(state.get("facts") or []), KnownTitles(self.knowledge_graph, set()))
        return [f"{title} {article}" for title, article in dict.fromkeys(named)]

    @staticmethod
    def _retrieval(state: AgentState) -> Retrieval:
        return Retrieval(
            vector_results=state.get("vector_results", []),
            graph_results=state.get("graph_results", []),
            article_results=state.get("article_results", []),
            unknown_laws=state.get("unknown_laws", []),
            guessed_results=state.get("guessed_results", []),
            scoped_results=state.get("scoped_results", []),
            web_results=state.get("web_results", []),
            title_results=state.get("title_results", []),
            reworded_results=state.get("reworded_results", []),
            regions=state.get("regions", []),
        )

    def _assess(self, state: AgentState) -> dict[str, Any]:
        retrieval = self._retrieval(state)
        trajectory = list(state.get("trajectory", []))
        # Checked once; a web-search pass reuses it unless it added sources (then None).
        checked = state.get("verification")
        if checked is None and self.settings.verify_sources:
            # The reader takes only the first verify.MAX_SOURCES: after a web search its
            # articles come first, then the closest pointed-at articles, then the search
            # hits (Retrieval.for_reading), so neither an issue's articles (POST /case
            # passes four) nor the rewording's fill every place.
            verification = verify(
                state["question"],
                retrieval.for_reading(),
                self.client,
                self.settings.verify_model_name,
                state.get("facts") or None,
            )
            checked = verification.to_dict()
            trajectory.append(
                {
                    "step": "source_verification",
                    "checked_count": len(verification.checked),
                    "supporting_count": len(verification.supporting),
                }
            )
        verification = Verification(**checked) if checked else None
        assessment = assess_trust(
            retrieval, self.settings.trust_threshold, verification, named_agencies(state["question"]), state["question"]
        )
        trajectory.append(
            {"step": "trust_assessment", **assessment.to_dict()}
        )
        return {"assessment": assessment, "verification": checked, "trajectory": trajectory}

    def _web_search(self, state: AgentState) -> dict[str, Any]:
        """Below the threshold, ask the web which articles answer the question.

        The web text is not a source: nothing checks it, so it never reaches the
        answer or the score. Only the articles it names that exist in the data are
        added, measured against the question like the rewording's guesses, and the
        sources are read again (verify.py), those articles first. They count toward
        the score only if that reading confirms one of them (trust.py), and the
        answer still rests on the corpus."""
        trajectory = list(state.get("trajectory", []))
        if self.chunk_store is None:
            trajectory.append({"step": "web_search", "skipped": "no_chunk_store"})
            return {"web_attempted": True, "trajectory": trajectory}
        question = state["question"]
        try:
            # Claude's web search tool; only the articles it names are kept.
            named = llm.ask(
                self.client, self.settings.chat_model, WEB_PROMPT + question, tools=[llm.WEB_SEARCH_TOOL], effort="low"
            )
            found, _ = find_named_articles(named, self.knowledge_graph, self.chunk_store, MAX_WEB_ARTICLES)
            retrieval = self._retrieval(state)
            # An article already among the sources but past the places the reader took
            # (verify.MAX_SOURCES) is as good as new: the web puts it first for the second
            # reading. Without a reading, only articles not yet among the sources.
            checked = set((state.get("verification") or {}).get("checked") or [])
            seen = checked or {source["id"] for source in retrieval.sources()}
            new = [result for result in found if result["id"] not in seen]
            measured = (
                self.vector_store.distances(self.vector_store.embed(question), [r["id"] for r in new])
                if new
                else {}
            )
        except Exception as error:  # the answer still goes ahead, flagged low confidence
            logger.warning("Web search fallback failed: %s", type(error).__name__)
            trajectory.append({"step": "web_search", "error_type": type(error).__name__})
            return {"web_attempted": True, "trajectory": trajectory}
        web_results = sorted(
            ({**result, "distance": measured.get(result["id"], 1.0)} for result in new),
            key=lambda result: result["distance"],
        )
        trajectory.append(
            {
                "step": "web_search",
                "named_articles": list(
                    dict.fromkeys(
                        f"{r['metadata'].get('document_title', '')} {r['metadata'].get('article_number', '')}"
                        for r in found
                    )
                ),
                "new_result_count": len(web_results),
            }
        )
        update: dict[str, Any] = {"web_attempted": True, "trajectory": trajectory}
        if web_results:
            # New sources: the reading must run again on them.
            update.update({"web_results": web_results, "verification": None})
        return update

    def _answer(self, state: AgentState) -> dict[str, Any]:
        retrieval = self._retrieval(state)
        all_sources = retrieval.sources()
        # As trust counted them: a source of another government or agency than the
        # question names is not marked as confirmed (trust.off_scope).
        supporting = state["assessment"].supporting or []
        # The answer is written from the confirmed sources and a few others, numbered
        # 1..n in the prompt; its markers are mapped back to the screen's numbering.
        sources = select_sources(
            all_sources,
            supporting,
            self.settings.answer_extra_sources,
            also=retrieval.answer_precedents(),
        )
        screen_number = {source["id"]: index for index, source in enumerate(all_sources, start=1)}
        marker_map = {index: screen_number[source["id"]] for index, source in enumerate(sources, start=1)}
        regions = state.get("regions") or []
        # Law and ordinance are told apart only when the reader confirmed an ordinance of
        # the place: a labor or lease question about a named place stays a law question.
        local = any(
            source["id"] in supporting and region_of(source["metadata"].get("source_path", "")) in regions
            for source in sources
        )
        trajectory = list(state.get("trajectory", []))

        facts = state.get("facts") or []

        def write(
            avoid: list[str] | None, contradicted: list[str] | None, unverified: list[str] | None
        ) -> str:
            reply = llm.ask(
                self.client,
                self.settings.answer_model_name,
                answer_prompt(
                    state["question"], sources, supporting, avoid, facts, contradicted, unverified, local, state.get("document")
                ),
                effort=self.settings.answer_effort,
            )
            # The source tags and fact labels are for the model; drop any it copied into the answer.
            text = strip_internal_marks(normalize_markers(reply) or "")
            text = renumber_markers(text, marker_map) or ""
            # A misspelt city the model wrote ("강주광역시") is put back from the question and sources.
            return fix_place_typos(text, [state["question"], *(s["text"][:300] for s in sources), *(
                s["metadata"].get("document_title", "") for s in sources
            )])

        written = write_checked(
            write,
            state["question"],
            facts,
            sources,
            self.knowledge_graph,
            lambda answer: contradicted_rules(answer, facts, self.client, self.settings.chat_model),
            self.settings.answer_model_name,
            state.get("document"),
        )
        trajectory.extend(written.steps)
        update: dict[str, Any] = {}
        if written.unsupported:
            # Most of the answer is unbacked: it is still given whole, flagged low confidence (D-26).
            assessment = state["assessment"]
            lowered = replace(
                assessment,
                trust_score=min(assessment.trust_score, NOT_VERIFIED_CAP),
                label="insufficient",
                reason_codes=[*assessment.reason_codes, written.unsupported],
                reasons=[*assessment.reasons, developer_reason(written.unsupported)],
            )
            update = {"assessment": lowered, "reasons": lowered.reasons}
        return {
            "status": "ANSWERED",
            "answer": written.answer,
            "article_check": written.article_check.to_dict(),
            "rule_check": {"contradicted": written.contradicted},
            "number_check": written.number_check.to_dict(),
            "trajectory": trajectory,
            **update,
        }

    @staticmethod
    def _low_confidence_action(state: dict[str, Any], assessment: TrustAssessment) -> str:
        """What to do next when the answer stands on weak sources."""
        # A local support question ("우리 구에서 받을 수 있는 지원금이 있나요?") is
        # usually too broad to find one ordinance for (live test R4).
        local = bool(state.get("regions")) and support_question(state["question"])
        unread = any(code["code"] == "verify_failed" for code in assessment.reason_codes)
        if unread:
            return "근거 확인이 잠시 실패했어요. 잠시 뒤에 같은 질문을 다시 보내면 더 정확한 답을 받을 수 있어요."
        if local:
            return (
                "어떤 지원인지(예: 돌봄 수당, 의료비, 교육비, 주거비) 구체적으로 적어 다시 물어봐 주세요. "
                "지원 금액과 신청 방법은 시청·구청·군청이나 주민센터에서 확인할 수 있어요."
            )
        return "겪은 일을 조금 더 자세히 적어 다시 물어보거나, 중요한 결정 전에는 전문가에게 확인해 주세요."

    @staticmethod
    def _follow_up_sources(retrieval: Retrieval, citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Other articles of the laws the answer cited, to ask about next."""
        sources = retrieval.sources()
        cited_titles = {c["document_title"] for c in citations if c["cited_in_answer"]}
        return [
            source
            for source, citation in zip(sources, citations)
            if not citation["cited_in_answer"] and citation["document_title"] in cited_titles
        ]

    def _route(self, state: AgentState) -> str:
        if state["assessment"].trust_score >= self.settings.trust_threshold:
            return "answer"
        if self.settings.web_search_enabled and not state.get("web_attempted"):
            return "web_search"
        # Still below the threshold: answer anyway, flagged as low confidence (_result).
        return "answer"

    def _build_workflow(self):
        workflow = StateGraph(AgentState)
        workflow.add_node("retrieve", self._retrieve)
        workflow.add_node("assess", self._assess)
        workflow.add_node("web_search", self._web_search)
        workflow.add_node("answer", self._answer)
        workflow.add_edge(START, "retrieve")
        workflow.add_edge("retrieve", "assess")
        workflow.add_conditional_edges(
            "assess",
            self._route,
            {"answer": "answer", "web_search": "web_search"},
        )
        workflow.add_edge("web_search", "assess")
        workflow.add_edge("answer", END)
        return workflow.compile()

    def query(
        self,
        question: str,
        top_k: int = 5,
        facts: list[str] | None = None,
        articles: list[str] | None = None,
        home: str | None = None,
        document: str | None = None,
    ) -> dict[str, Any]:
        for event, data in self.query_events(question, top_k, facts, articles, home, document):
            if event == "result":
                return data
        raise RuntimeError("the workflow ended without a result")

    def query_events(
        self,
        question: str,
        top_k: int = 5,
        facts: list[str] | None = None,
        articles: list[str] | None = None,
        home: str | None = None,
        document: str | None = None,
    ):
        """("stage", step name) as each step of the workflow finishes ("retrieve",
        "assess", "answer" …), then ("result", the same dict query returns), so a screen
        can show progress during the seconds an answer takes. home is the place the
        person set on screen ("광주광역시 북구"). document is the uploaded text (D-68): it
        goes to the answer prompt and the number check only, not to the search."""
        state: dict[str, Any] = {
            "question": question,
            "top_k": top_k,
            "facts": facts or [],
            "articles": articles or [],
            "home": home,
            "document": document,
            "trajectory": [],
        }
        # Seconds each step took ("assess" twice after a web search: added up), to see
        # where an answer's time goes.
        timings: dict[str, float] = {}
        started = time.perf_counter()
        for update in self.workflow.stream(state, stream_mode="updates"):
            for step, values in update.items():
                now = time.perf_counter()
                timings[step] = round(timings.get(step, 0.0) + now - started, 2)
                started = now
                state.update(values or {})
                yield "stage", step
        yield "result", {**self._result(state), "timings": timings}

    def _precedent_index(self) -> PrecedentCitations | None:
        """The citation index (D-69), opened once; None when it has not been built."""
        if "_citation_index" not in self.__dict__:
            try:
                self.__dict__["_citation_index"] = PrecedentCitations.load(self.settings.precedent_citations_path)
            except Exception:
                self.__dict__["_citation_index"] = None
        return self.__dict__["_citation_index"]

    def _result(self, state: dict[str, Any]) -> dict[str, Any]:
        assessment = state["assessment"]
        retrieval = self._retrieval(state)
        supporting = assessment.supporting
        quotes = (state.get("verification") or {}).get("quotes") or {}
        named = (state.get("article_check") or {}).get("mentions")
        citations = build_citations(retrieval, state.get("answer"), supporting, named)
        for citation in citations:
            # The sentence the reader quoted as the answer, and whom to ask about an ordinance.
            if citation["chunk_id"] in quotes and citation["verified"]:
                citation["quote"] = quotes[citation["chunk_id"]]
            office = ordinance_office(self.settings.raw_markdown_dir, citation.get("source_path", ""))
            if office:
                citation["office"] = office
        if self.chunk_store is not None:
            counts = precedent_counts(retrieval.sources(), self.knowledge_graph, self.chunk_store)
            for citation in citations:
                if citation["chunk_id"] in counts:
                    citation["cited_by_precedents"] = counts[citation["chunk_id"]]
        # Precedent sources say if a later decision overruled them (D-73).
        statuses = precedent_statuses(citations, self.chunk_store, self._precedent_index(), self.knowledge_graph)
        for citation in citations:
            if citation.get("document_id") in statuses:
                citation["status"] = statuses[citation["document_id"]]
        # Below the threshold the answer is still given, with a warning that says why
        # (docs/decisions.md D-26: nothing is withheld).
        low_confidence = assessment.trust_score < assessment.threshold or assessment.label == "insufficient"
        warnings = user_reasons(assessment) if low_confidence else []
        if low_confidence and not warnings:
            warnings = [UNSURE]
        return {
            "status": state["status"],
            # Ordinance folders searched ("대구광역시/동구"); [] when all were, or none.
            "regions": retrieval.regions,
            "trust_score": assessment.trust_score,
            "threshold": assessment.threshold,
            "low_confidence": low_confidence,
            "warnings": warnings,
            "message": (
                "신뢰도가 낮은 답변입니다. 확실한 법률 근거를 찾지 못해 틀릴 수 있으니 참고만 해 주세요."
                if low_confidence
                else None
            ),
            "answer": state.get("answer"),
            # How the question was reworded for search, shown as "찾아본 내용".
            "interpretation": state.get("interpretation"),
            "verification": state.get("verification"),
            # Articles the answer names, and which of them no source backs.
            "article_check": state.get("article_check"),
            # Rule findings the answer still goes against after its one rewrite.
            "rule_check": state.get("rule_check"),
            # Dates and amounts in the answer that nothing backs, after its one rewrite.
            "number_check": state.get("number_check"),
            "trust": assessment.to_dict(),
            "citations": citations,
            # Precedents found for the situation, with code-made result labels (D-70).
            "similar_cases": similar_cases(citations, self.chunk_store, statuses),
            "reasons": state.get("reasons", assessment.reasons),
            "suggested_action": self._low_confidence_action(state, assessment) if low_confidence else None,
            "user_reasons": warnings,
            "suggested_questions": suggested_questions(self._follow_up_sources(retrieval, citations)),
            "trajectory": state["trajectory"],
        }
