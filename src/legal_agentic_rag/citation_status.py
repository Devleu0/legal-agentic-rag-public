"""Whether a precedent was later overruled, and whether the articles it rests on changed
after it was decided (D-73), the way a citator marks a case. Read from court text and
the statute data by code, no model.

Both parts say nothing when they cannot be sure: an index built before overrulings were
read, a law or article our statutes do not hold, or an old version of a law ("구 ...
(... 개정되기 전의 것)") gives no claim, and "unchanged" is never claimed.
"""

import re
from datetime import date
from typing import Any

from legal_agentic_rag.article_dates import amendment_days
from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.citations import is_scheduled, precedent_details
from legal_agentic_rag.graph import KnowledgeGraph
from legal_agentic_rag.precedent_citations import PrecedentCitations

# The precedent names a version of the law that was already replaced when it was decided.
OLD_VERSION = re.compile(r"개정되기\s*전|폐지되기\s*전|전의\s*것|(?:^|[\s\[\]\d.,])구\s+[가-힣]")
MAX_ARTICLES = 12
# "제23조 삭제 <2021.5.18>" is the whole text of a repealed article.
REPEALED = re.compile(r"^\s*#*\s*제\s*\d+\s*조(?:\s*의\s*\d+)?\s*삭제")


def overruled_by(
    document_id: str, citations: PrecedentCitations | None, chunk_store: ChunkStore
) -> list[dict[str, str]]:
    """The later decisions of ours that overrule this precedent, newest first.

    Empty both when none do and when the index cannot say; the caller shows nothing."""
    if citations is None or not document_id:
        return []
    documents = chunk_store.precedent_documents()
    found = []
    for row in citations.overruled_by(document_id):
        path = documents.get(row["document_id"])
        if not path:
            continue
        details = precedent_details({"source_path": path})
        found.append(
            {
                "document_id": row["document_id"],
                "case_number": details["case_number"] or row["case_number"],
                "court": details["court"],
                "decision_date": details["decision_date"] or row["date"],
                "source": row["source"],
            }
        )
    return found


def changed_articles(
    articles_text: str, decision_date: str, graph: KnowledgeGraph | None, chunk_store: ChunkStore | None
) -> list[dict[str, Any]]:
    """Articles listed under 참조조문 whose amendment notes name a date after the decision.

    Each is {"law", "article", "amended_on", "scheduled", "repealed"}. An article that
    carries no later amendment note, or that cannot be found in our statutes, is left
    out: that is not a statement that it is unchanged."""
    if graph is None or chunk_store is None or not articles_text or not decision_date:
        return []
    try:
        decided = date.fromisoformat(decision_date)
    except ValueError:
        return []
    entries = [re.sub(r"^[-*\s]+", "", entry).strip() for entry in re.split(r"\s*/\s*|\n", articles_text)]
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in filter(None, entries):
        if OLD_VERSION.search(entry):
            continue
        named, _ = graph.question_articles(entry)
        for title, article in dict.fromkeys(named):
            if (title, article) in found or len(found) >= MAX_ARTICLES:
                continue
            statutes = [
                record
                for raw_title in graph.raw_titles(title)
                for record in chunk_store.find_article(raw_title, article)
                if record["metadata"].get("authority_type") == "statute"
            ]
            days = {day for record in statutes for day in amendment_days(record["text"])}
            latest = max(days, default=None)
            if latest is None or latest <= decided:
                continue
            current = max((r["metadata"].get("effective_date", "") for r in statutes if not r["is_short"]), default="")
            found[(title, article)] = {
                "law": title,
                "article": article,
                "amended_on": latest.isoformat(),
                "scheduled": is_scheduled(current or None),
                "repealed": all(REPEALED.match(record["text"]) for record in statutes),
            }
    return list(found.values())


def citation_status(
    document_id: str,
    decision_date: str,
    articles_text: str,
    citations: PrecedentCitations | None,
    graph: KnowledgeGraph | None,
    chunk_store: ChunkStore,
) -> dict[str, Any]:
    """{"overruled_by": [...], "changed_articles": [...]}; a failure gives empty lists so
    a precedent is never held back for its status."""
    try:
        overruled = overruled_by(document_id, citations, chunk_store)
    except Exception:
        overruled = []
    try:
        changed = changed_articles(articles_text, decision_date, graph, chunk_store)
    except Exception:
        changed = []
    return {"overruled_by": overruled, "changed_articles": changed}
