"""The precedent view: one precedent's own highlights, ruling, and what links to it (D-69).

Everything here is cut or counted by code from the stored text. The 판시사항 and 판결요지
are the court's own summary, shown as the "판례 요점"; the result label is a rule over the
주문 text (never a model), always shown next to the 주문 itself; citation counts come from
the 참조판례 sections of our own collection only (precedent_citations); similar precedents
reuse vectors already in Qdrant, so nothing is embedded or paid for.
"""

import re
from pathlib import Path
from typing import Any

from legal_agentic_rag.chunk_store import CASE_NUMBER, ChunkStore, chunk_body
from legal_agentic_rag.citation_status import citation_status
from legal_agentic_rag.citations import precedent_details
from legal_agentic_rag.graph import KnowledgeGraph
from legal_agentic_rag.precedent_citations import PrecedentCitations, parse_cited_cases, resolve

# Sections in the order the screen shows them; 주문 is cut out of the full text (판례내용).
HIGHLIGHT_HEADINGS = ("판시사항", "판결요지")
SECTION_HEADINGS = ("판시사항", "판결요지", "참조조문", "참조판례", "판례내용")
MAX_CITED_BY = 20
MAX_SIMILAR = 5
# Precedents found for the person's situation shown under an answer (D-70).
MAX_SITUATION_CASES = 5
SITUATION_SUMMARY_CHARS = 120
# Chunks asked of Qdrant before they are cut to MAX_SIMILAR documents: one precedent is
# several chunks, and the closest chunks often belong to the same few cases.
SIMILAR_CANDIDATES = 40
MAX_ORDER_CHARS = 2000
UNCLEAR_LABEL = "주문을 읽어 보세요"

ORDER_START = re.compile(r"【\s*주\s*문\s*】")
ORDER_END = re.compile(r"【\s*이\s*유\s*】|【\s*청\s*구\s*취\s*지\s*】|【\s*신\s*청\s*취\s*지\s*】")
NEXT_BRACKET = re.compile(r"【")


def extract_order(full_text: str) -> str:
    """The 주문 between 【주 문】 and 【이 유】, or "" when the judgment has none."""
    start = ORDER_START.search(full_text)
    if not start:
        return ""
    rest = full_text[start.end() :]
    end = ORDER_END.search(rest) or NEXT_BRACKET.search(rest)
    order = rest[: end.start()] if end else rest
    return order.strip()[:MAX_ORDER_CHARS].strip()


def _flat(text: str) -> str:
    return re.sub(r"\s+", "", re.sub(r"[*\\]", "", text))


# What an order gives the plaintiff: pay, hand over, cancel a disposition, and so on.
GRANTED = re.compile(
    r"피고(?:들|\S{0,12}?)(?:은|는|이|가)?[^.。]{0,120}?"
    r"(?:지급|인도|이행|이전|말소|반환|변경|철거|배상|청산|제거|취소|확인)(?:하라|하여라|한다)"
)
DISPOSITION_CANCELLED = re.compile(r"(?:처분|결정|판정|재결|부과|통지)[^.。]{0,60}?(?:을|를)취소한다")


def result_label(order: str) -> str | None:
    """A short result for a 주문, by rule; None when the order is not clearly one of them.

    The 주문 is always shown beside the label, so a label that is too general costs
    little, while one that is wrong would mislead: anything mixed is left unlabeled."""
    flat = _flat(order)
    if not flat:
        return None
    if re.search(r"헌법에위반되지아니한다", flat):
        return "합헌"
    if re.search(r"헌법에합치되지아니한다", flat):
        return "헌법불합치"
    if re.search(r"헌법에위반된다|위헌임을확인", flat):
        return "위헌"
    reversed_ = "파기" in flat
    if reversed_:
        partial = bool(re.search(r"원심판결(?:중|의)[^.。]{0,80}?부분을?파기|일부를?파기|나머지.*(?:상고를?기각)", flat))
        if "환송" in flat:
            return "일부 파기 환송" if partial else "파기 환송"
        if "이송" in flat:
            return "일부 파기 이송" if partial else "파기 이송"
        return "일부 파기" if partial else "원심 파기"
    appeal = re.search(r"(상고|항소|재항고|특별항고|항고)(?:를|은)?(?:모두)?(기각|각하)한다", flat)
    if appeal:
        return f"{appeal.group(1)} {appeal.group(2)}"
    if re.search(r"(?:이사건)?(?:소|청구)(?:를|는)?각하한다|소를각하", flat):
        return "소 각하"
    if "공소를기각" in flat or "공소기각" in flat:
        return "공소 기각"
    if re.search(r"무죄", flat):
        return None if re.search(r"에처한다|유죄", flat) else "무죄"
    if re.search(r"(?:징역|금고|벌금|구류|과료)[^.。]{0,60}?에처한다", flat):
        return "유죄"
    dismissed = re.search(r"원고(?:들)?의(?:나머지)?청구(?:를|는)?(?:모두)?기각", flat)
    granted = bool(GRANTED.search(order.replace("\n", " "))) or bool(DISPOSITION_CANCELLED.search(flat))
    if "기각" in flat or "나머지청구" in flat:
        if granted and (dismissed or re.search(r"나머지|청구중", flat)):
            return "일부 승소"
        if dismissed and not granted:
            return "원고 패소"
        return None
    if granted:
        return "원고 승소"
    return None


def _case_type_from_front_matter(raw_dir: Path, source_path: str) -> str:
    """사건종류 from the raw file's front matter; "" when the raw file is not on this machine."""
    from legal_agentic_rag.parser import _frontmatter

    path = raw_dir / source_path
    try:
        header, _ = _frontmatter(path.read_text(encoding="utf-8", errors="replace"), path)
    except (OSError, ValueError):
        return ""
    return str(header.get("사건종류") or "")


def _field_of_path(source_path: str) -> str:
    """"precedent-kr-main/민사/대법원/…" → "민사": the folder the collection files it under."""
    parts = source_path.split("/")
    return parts[1] if len(parts) >= 4 else ""


def sections_of(records: list[dict[str, Any]]) -> dict[str, str]:
    """A document's text per heading, its chunks joined in stored order."""
    parts: dict[str, list[str]] = {}
    for record in records:
        heading = record["metadata"].get("section_heading", "").lstrip("#").strip()
        if heading not in SECTION_HEADINGS:
            continue
        parts.setdefault(heading, []).append(chunk_body(record["text"]))
    return {heading: "\n".join(part for part in texts if part).strip() for heading, texts in parts.items()}


def find_source_paths(chunk_store: ChunkStore, document_id: str | None = None, case_number: str | None = None) -> list[str]:
    """The files a document id or a case number names, newest decision first."""
    if document_id:
        path = chunk_store.precedent_documents().get(document_id)
        return [path] if path else []
    if case_number and CASE_NUMBER.fullmatch(case_number.strip()):
        paths = chunk_store.precedent_paths(case_number.strip())
        return sorted(paths, key=lambda path: precedent_details({"source_path": path})["decision_date"], reverse=True)
    return []


def _card(chunk_store: ChunkStore, source_path: str) -> dict[str, Any] | None:
    card = chunk_store.precedent_card(source_path)
    if card is None:
        return None
    metadata = card["metadata"]
    return {
        "document_id": card["document_id"],
        "document_title": card["document_title"],
        "source_url": metadata.get("source_url", ""),
        **precedent_details(metadata),
    }


def cited_by(document_id: str, citations: PrecedentCitations | None, chunk_store: ChunkStore) -> dict[str, Any]:
    """Our precedents that list this one, newest first. Counts only what our collection holds."""
    if citations is None:
        return {"available": False, "count": 0, "precedents": []}
    paths = chunk_store.precedent_documents()
    found = [paths[citing] for citing in citations.cited_by(document_id) if citing in paths]
    found.sort(key=lambda path: precedent_details({"source_path": path})["decision_date"], reverse=True)
    cards = [card for card in (_card(chunk_store, path) for path in found[:MAX_CITED_BY]) if card]
    return {"available": True, "count": len(found), "precedents": cards}


def cites(source_path: str, text: str, chunk_store: ChunkStore) -> list[dict[str, Any]]:
    """The cases this precedent's 참조판례 lists, linked to our document when we have it."""
    own = chunk_store.precedent_document_for_path(source_path)
    items = []
    for case in parse_cited_cases(text)[: MAX_CITED_BY * 2]:
        document_id = resolve(case, chunk_store)
        card = None
        if document_id and document_id != own:
            card = _card(chunk_store, chunk_store.precedent_documents()[document_id])
        elif document_id == own:
            continue
        items.append(
            {
                "case_number": case.case_number,
                "court": card["court"] if card else case.court,
                "decision_date": card["decision_date"] if card else case.date,
                "document_id": card["document_id"] if card else None,
                "document_title": card["document_title"] if card else "",
            }
        )
    return items


def referenced_articles(text: str, graph: KnowledgeGraph | None) -> list[dict[str, Any]]:
    """The entries of 참조조문 with a lookup query for each article the graph can name."""
    entries = [re.sub(r"^[-*\s]+", "", entry).strip() for entry in re.split(r"\s*/\s*|\n", text)]
    result = []
    for entry in filter(None, entries):
        lookups: list[str] = []
        if graph is not None:
            named, _ = graph.question_articles(entry)
            lookups = list(dict.fromkeys(f"{title} {article}" for title, article in named))
        result.append({"text": entry, "lookups": lookups})
    return result


def similar(
    client: Any, collection: str, chunk_store: ChunkStore, records: list[dict[str, Any]], source_path: str
) -> dict[str, Any]:
    """The closest other precedents by the stored vector of this one's summary chunk.

    No embedding is made: the point is read back from Qdrant and used as the query.
    Unavailable (no client, server down, point missing) gives an empty list and a flag."""
    if client is None:
        return {"available": False, "precedents": []}
    from qdrant_client import models

    from legal_agentic_rag.qdrant_store import point_id

    chunk = next(
        (
            record
            for heading in (*HIGHLIGHT_HEADINGS, "판례내용")
            for record in records
            if record["metadata"].get("section_heading", "").lstrip("#").strip() == heading and not record["is_short"]
        ),
        None,
    )
    if chunk is None:
        return {"available": True, "precedents": []}
    try:
        points = client.retrieve(collection_name=collection, ids=[point_id(chunk["id"])], with_vectors=True)
        if not points or points[0].vector is None:
            return {"available": False, "precedents": []}
        found = client.query_points(
            collection_name=collection,
            query=points[0].vector,
            limit=SIMILAR_CANDIDATES,
            query_filter=models.Filter(
                must=[models.FieldCondition(key="authority_type", match=models.MatchValue(value="precedent"))],
                must_not=[
                    models.FieldCondition(key="source_path", match=models.MatchValue(value=source_path)),
                    models.FieldCondition(key="is_short", match=models.MatchValue(value=True)),
                ],
            ),
            with_payload=["chunk_id", "source_path"],
        ).points
    except Exception:  # server down, collection missing, timeout: the rest of the view still works
        return {"available": False, "precedents": []}
    cards: list[dict[str, Any]] = []
    seen: set[str] = set()
    for point in found:
        path = (point.payload or {}).get("source_path", "")
        if not path or path == source_path or path in seen:
            continue
        seen.add(path)
        card = _card(chunk_store, path)
        if card:
            cards.append(card)
        if len(cards) == MAX_SIMILAR:
            break
    return {"available": True, "precedents": cards}


def precedent_view(
    source_path: str,
    chunk_store: ChunkStore,
    graph: KnowledgeGraph | None,
    citations: PrecedentCitations | None,
    raw_dir: Path | None = None,
    vector_client: Any = None,
    collection: str = "",
) -> dict[str, Any] | None:
    """The precedent view for one file; None when the chunk store has no chunks for it."""
    records = chunk_store.find_by_source_path(source_path)
    if not records:
        return None
    metadata = records[0]["metadata"]
    texts = sections_of(records)
    full_text = texts.get("판례내용", "")
    order = extract_order(full_text)
    label = result_label(order)
    details = precedent_details(metadata)
    document_id = metadata.get("document_id") or chunk_store.precedent_document_for_path(source_path) or ""
    case_type = (_case_type_from_front_matter(raw_dir, source_path) if raw_dir else "") or _field_of_path(source_path)

    sections = [
        {"key": key, "heading": heading, "text": texts[heading]}
        for key, heading in (
            ("summary", "판시사항"),
            ("holding", "판결요지"),
            ("articles", "참조조문"),
            ("cases", "참조판례"),
        )
        if texts.get(heading)
    ]
    if order:
        sections.append({"key": "order", "heading": "주문", "text": order})
    if full_text:
        sections.append({"key": "full", "heading": "전문", "text": full_text})
    return {
        "document_id": document_id,
        "document_title": metadata.get("document_title", ""),
        **details,
        "case_type": case_type,
        "source_url": metadata.get("source_url", ""),
        "source_path": source_path,
        # label None: no rule matched, the screen says UNCLEAR_LABEL and shows the order.
        "result": {"label": label, "unclear_text": UNCLEAR_LABEL, "order": order},
        "highlights": [{"heading": heading, "text": texts[heading]} for heading in HIGHLIGHT_HEADINGS if texts.get(heading)],
        "sections": sections,
        "referenced_articles": referenced_articles(texts.get("참조조문", ""), graph),
        "status": citation_status(
            document_id, details["decision_date"], texts.get("참조조문", ""), citations, graph, chunk_store
        ),
        "cited_by": cited_by(document_id, citations, chunk_store),
        "cites": cites(source_path, texts.get("참조판례", ""), chunk_store),
        "similar": similar(vector_client, collection, chunk_store, records, source_path),
    }


def lookup_precedent(
    chunk_store: ChunkStore,
    graph: KnowledgeGraph | None,
    citations: PrecedentCitations | None,
    document_id: str | None = None,
    case_number: str | None = None,
    raw_dir: Path | None = None,
    vector_client: Any = None,
    collection: str = "",
) -> dict[str, Any] | None:
    """The view for a document id, or for a case number (the newest decision when several
    files carry it, the others listed under other_matches); None when nothing matches."""
    paths = find_source_paths(chunk_store, document_id, case_number)
    if not paths:
        return None
    view = precedent_view(paths[0], chunk_store, graph, citations, raw_dir, vector_client, collection)
    if view is None:
        return None
    view["other_matches"] = [card for card in (_card(chunk_store, path) for path in paths[1:]) if card]
    return view


def _first_item(text: str, limit: int) -> str:
    """The first line of a court's 판시사항, cut to `limit` characters."""
    for line in text.splitlines():
        line = re.sub(r"[*\\#]", "", line).strip()
        if line:
            return line if len(line) <= limit else line[:limit].rstrip() + "…"
    return ""


def precedent_statuses(
    citations: list[dict[str, Any]],
    chunk_store: ChunkStore | None,
    index: PrecedentCitations | None,
    graph: KnowledgeGraph | None,
) -> dict[str, dict[str, Any]]:
    """The citation status (overruled, articles changed since) of each precedent among an
    answer's sources, by document id, read from stored text only (D-73). A source that
    cannot be read is left out, and any failure gives {}."""
    if chunk_store is None:
        return {}
    statuses: dict[str, dict[str, Any]] = {}
    try:
        for citation in citations:
            document_id = citation.get("document_id") or ""
            if citation.get("authority_type") != "precedent" or not document_id or document_id in statuses:
                continue
            records = chunk_store.find_by_source_path(citation.get("source_path", ""))
            if records:
                statuses[document_id] = citation_status(
                    document_id,
                    precedent_details({"source_path": citation["source_path"]})["decision_date"],
                    sections_of(records).get("참조조문", ""),
                    index,
                    graph,
                    chunk_store,
                )
    except Exception:
        return {}
    return statuses


def similar_cases(
    citations: list[dict[str, Any]],
    chunk_store: ChunkStore | None,
    statuses: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Precedents the answer's search found for the person's situation (D-70).

    Made by code from the stored text, no model: the result label is a rule over the 주문
    (result_label) shown with the 주문 itself, and the summary is the court's own first
    판시사항 item. Cited precedents come first, then the rest in retrieval order. Any
    failure gives [] so an answer is never held back for this card."""
    if chunk_store is None:
        return []
    try:
        picked: dict[str, dict[str, Any]] = {}
        for citation in citations:
            document_id = citation.get("document_id") or ""
            if citation.get("authority_type") != "precedent" or not document_id:
                continue
            entry = picked.setdefault(document_id, citation)
            entry["cited_in_answer"] = bool(entry.get("cited_in_answer") or citation.get("cited_in_answer"))
        ordered = sorted(picked.values(), key=lambda citation: not citation.get("cited_in_answer"))
        cases = []
        for citation in ordered:
            records = chunk_store.find_by_source_path(citation.get("source_path", ""))
            if not records:
                continue
            texts = sections_of(records)
            order = extract_order(texts.get("판례내용", ""))
            cases.append(
                {
                    "document_id": citation["document_id"],
                    "court": citation.get("court", ""),
                    "decision_date": citation.get("decision_date", ""),
                    "case_number": citation.get("case_number", ""),
                    "document_title": citation.get("document_title", ""),
                    "result": {"label": result_label(order), "order": order},
                    "summary": _first_item(texts.get("판시사항", ""), SITUATION_SUMMARY_CHARS),
                    "cited_in_answer": bool(citation.get("cited_in_answer")),
                    "quote": citation.get("quote", ""),
                    "status": (statuses or {}).get(citation["document_id"]) or {"overruled_by": [], "changed_articles": []},
                }
            )
            if len(cases) == MAX_SITUATION_CASES:
                break
        return cases
    except Exception:
        return []
