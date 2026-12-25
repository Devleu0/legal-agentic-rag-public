"""Direct article lookup: "민법 제750조", "민법 750조" or "민법 750" → its text and
the precedents that cite it."""

import re
from typing import Any

from legal_agentic_rag.citations import is_scheduled, precedent_details
from legal_agentic_rag.graph import KnowledgeGraph

# "750조" / "750조의2" without the leading 제.
BARE_ARTICLE = re.compile(r"(?<![제\d])(?<!제\s)(\d+)\s*조(?:\s*의\s*(\d+))?")
# "민법 750" / "민법 750의2": a law name followed by a bare number.
TRAILING_NUMBER = re.compile(r"(\D)\s*(\d+)(?:\s*의\s*(\d+))?\s*$")
MAX_RECENT_PRECEDENTS = 10
MAX_SAME_CHAPTER = 3
# "##### 제750조 (불법행위의 내용)" → "불법행위의 내용"
ARTICLE_HEADING = re.compile(r"^\s*#*\s*제\s*\d+\s*조(?:\s*의\s*\d+)?\s*\(([^)]*)\)")
ARTICLE_NUMBER = re.compile(r"제(\d+)조(?:의(\d+))?")


def _article(number: str, branch: str | None) -> str:
    return f"제{number}조" + (f"의{branch}" if branch else "")


def normalize_query(query: str) -> str:
    """Spell article numbers the way laws do, so "민법 750" reads as "민법 제750조"."""
    query = BARE_ARTICLE.sub(lambda match: _article(match[1], match[2]), query.strip())
    if not re.search(r"\d\s*조", query):
        query = TRAILING_NUMBER.sub(lambda match: f"{match[1]} {_article(match[2], match[3])}", query)
    return query


def lookup_articles(query: str, graph: KnowledgeGraph, chunk_store: Any) -> dict[str, Any]:
    normalized = normalize_query(query)
    named, unknown = graph.question_articles(normalized)
    articles = []
    for title, article in named:
        records = [
            record
            for raw_title in graph.raw_titles(title)
            for record in chunk_store.find_article(raw_title, article)
        ]
        if not records:
            continue
        # Heading-only or "삭제" chunks only when nothing longer exists.
        shown = [record for record in records if not record["is_short"]] or records
        articles.append(
            {
                "title": title,
                "article_number": article,
                "versions": [_version(record) for record in shown],
                "cited_by": _cited_by(records, graph, chunk_store),
                "same_chapter": _same_chapter(shown[0], chunk_store),
            }
        )
    return {"query": normalized, "articles": articles, "unknown_laws": unknown}


def article_heading(text: str) -> str:
    match = ARTICLE_HEADING.match(text)
    return match[1].strip() if match else ""


def _article_order(article_number: str) -> tuple[int, int]:
    match = ARTICLE_NUMBER.search(article_number)
    return (int(match[1]), int(match[2] or 0)) if match else (0, 0)


def _same_chapter(record: dict[str, Any], chunk_store: Any) -> list[dict[str, str]]:
    """The nearest other articles under the same part and chapter of the same law."""
    metadata = record["metadata"]
    section = metadata.get("section_path")
    if not section:
        return []
    here = _article_order(metadata.get("article_number", ""))
    neighbours: dict[str, dict[str, Any]] = {}
    for other in chunk_store.find_by_source_path(metadata.get("source_path", "")):
        number = other["metadata"].get("article_number", "")
        if (
            other["is_short"]
            or not number
            or number == metadata.get("article_number")
            or other["metadata"].get("section_path") != section
        ):
            continue
        neighbours.setdefault(number, other)
    nearest = sorted(
        neighbours.items(),
        key=lambda item: (
            abs(_article_order(item[0])[0] - here[0]),
            _article_order(item[0]),
        ),
    )[:MAX_SAME_CHAPTER]
    return [
        {
            "title": other["metadata"].get("document_title", ""),
            "article_number": number,
            "heading": article_heading(other["text"]),
        }
        for number, other in sorted(nearest, key=lambda item: _article_order(item[0]))
    ]


def precedent_counts(sources: list[dict[str, Any]], graph: KnowledgeGraph, chunk_store: Any) -> dict[str, int]:
    """Precedent documents citing each non-precedent source, for "이 조문을 인용한 판례 N건".

    Runs on every answer, and a common article (민법 제750조) is cited by thousands of
    chunks, so this counts documents without reading their metadata as _cited_by does."""
    return {
        source["id"]: len(
            {
                document_id
                for document_id, authority_type in chunk_store.document_types(graph.cited_by(source["id"]))
                if authority_type == "precedent" and document_id != source["metadata"].get("document_id")
            }
        )
        for source in sources
        if source["metadata"].get("authority_type") not in {"precedent", "web"}
        and source["metadata"].get("article_number")
    }


def _version(record: dict[str, Any]) -> dict[str, Any]:
    metadata = record["metadata"]
    return {
        "heading": article_heading(record["text"]),
        "chunk_id": record["id"],
        "document_title": metadata.get("document_title", ""),
        "authority_type": metadata.get("authority_type", ""),
        "source_path": metadata.get("source_path", ""),
        "source_url": metadata.get("source_url", ""),
        "effective_date": metadata.get("effective_date", ""),
        "scheduled": is_scheduled(metadata.get("effective_date")),
        "section_path": metadata.get("section_path", ""),
        "text": record["text"],
    }


def _cited_by(records: list[dict[str, Any]], graph: KnowledgeGraph, chunk_store: Any) -> dict[str, Any]:
    """Documents citing any chunk of the article, counted once per document."""
    own_documents = {record["metadata"].get("document_id") for record in records}
    citing_ids = list(dict.fromkeys(
        chunk_id for record in records for chunk_id in graph.cited_by(record["id"])
    ))
    precedents: dict[str, dict[str, Any]] = {}
    others: set[str] = set()
    for summary in chunk_store.summaries(citing_ids):
        document_id = summary["document_id"]
        if document_id in own_documents:
            continue
        if summary["authority_type"] != "precedent":
            others.add(document_id)
        elif document_id not in precedents:
            metadata = summary["metadata"]
            precedents[document_id] = {
                "chunk_id": summary["id"],
                "document_id": document_id,
                "document_title": metadata.get("document_title", ""),
                "source_url": metadata.get("source_url", ""),
                **precedent_details(metadata),
            }
    recent = sorted(precedents.values(), key=lambda item: item["decision_date"], reverse=True)
    return {
        "precedent_documents": len(precedents),
        "other_documents": len(others),
        "recent_precedents": recent[:MAX_RECENT_PRECEDENTS],
    }
