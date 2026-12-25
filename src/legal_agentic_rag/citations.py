"""Shape retrieved sources for display: numbered citations and low-confidence warnings."""

import re
from pathlib import PurePosixPath
from typing import Any

from legal_agentic_rag.article_dates import is_scheduled
from legal_agentic_rag.graph import normalize_title
from legal_agentic_rag.reasons import UNSURE, user_reason
from legal_agentic_rag.retrieval import Retrieval
from legal_agentic_rag.trust import AUTHORITY_WEIGHTS, TrustAssessment

ANSWER_MARKER = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
PRECEDENT_FILE = re.compile(r"^(?P<court>.+?)_(?P<date>\d{4}-\d{2}-\d{2})_(?P<case>.+)$")
MAX_SUGGESTED_QUESTIONS = 3


# Models sometimes write citation markers with full-width or lenticular brackets.
OTHER_MARKER = re.compile(r"[【［〔]\s*(\d+(?:\s*[,，]\s*\d+)*)\s*[】］〕]")


def normalize_markers(answer: str | None) -> str | None:
    """Rewrite 【1】, ［1］ or 〔1, 2〕 as [1] / [1, 2] so the UI can link them."""
    if not answer:
        return answer
    return OTHER_MARKER.sub(lambda match: "[" + match.group(1).replace("，", ",") + "]", answer)


def renumber_markers(answer: str | None, mapping: dict[int, int]) -> str | None:
    """Rewrite each [n] (and [n, m]) with mapping[n]: the answer was written over a
    shorter numbered list (orchestrator.select_sources) and the screen numbers the
    whole one. A number not in the mapping (one the model made up) is left as it is."""
    if not answer:
        return answer

    def replace(match: re.Match[str]) -> str:
        numbers = [int(number) for number in match.group(1).split(",")]
        return "[" + ", ".join(str(mapping.get(number, number)) for number in numbers) + "]"

    return ANSWER_MARKER.sub(replace, answer)


def cited_numbers(answer: str | None) -> set[int]:
    if not answer:
        return set()
    return {
        int(number)
        for group in ANSWER_MARKER.findall(answer)
        for number in group.split(",")
    }


def precedent_details(metadata: dict[str, Any]) -> dict[str, str]:
    """Court, decision date and case number of a precedent, read from its file name."""
    match = PRECEDENT_FILE.match(PurePosixPath(metadata.get("source_path", "")).stem)
    if not match:
        return {"court": "", "decision_date": "", "case_number": metadata.get("사건번호", "")}
    return {
        "court": match["court"],
        "decision_date": match["date"],
        "case_number": metadata.get("사건번호") or match["case"],
    }


def build_citations(
    retrieval: Retrieval,
    answer: str | None,
    supporting: list[str] | None = None,
    named: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Sources numbered as the answer prompt numbered them, with how each was found.

    named is the article check's mentions (answer_check.py): a source the answer names
    by law and article ("주택임대차보호법 제6조 제1항") counts as cited even without its
    [n] marker, which the model sometimes leaves out."""
    article_ids = {result["id"] for result in retrieval.article_results}
    vector_ids = {result["id"] for result in retrieval.vector_results}
    guessed_ids = {result["id"] for result in retrieval.guessed_results}
    scoped_ids = {result["id"] for result in retrieval.scoped_results}
    web_ids = {result["id"] for result in retrieval.web_results}
    title_ids = {result["id"] for result in retrieval.title_results}
    reworded_ids = {result["id"] for result in retrieval.reworded_results}
    cited = cited_numbers(answer)
    named_articles = {
        (normalize_title(mention["law"]), mention["article"])
        for mention in named or []
        if mention.get("status") == "source"
    }
    citations = []
    for number, source in enumerate(retrieval.sources(), start=1):
        metadata = source["metadata"]
        authority_type = metadata.get("authority_type", "web")
        citation = {
            "number": number,
            "chunk_id": source["id"],
            "found_by": (
                "article" if source["id"] in article_ids
                else "vector" if source["id"] in vector_ids
                else "guessed" if source["id"] in guessed_ids
                else "scoped" if source["id"] in scoped_ids
                else "web" if source["id"] in web_ids
                else "title" if source["id"] in title_ids
                else "reworded" if source["id"] in reworded_ids
                else "graph"
            ),
            "cited_in_answer": number in cited
            or (normalize_title(metadata.get("document_title", "")), metadata.get("article_number", "")) in named_articles,
            # A model read this source and judged it to answer the question.
            "verified": bool(supporting) and source["id"] in supporting,
            "document_title": metadata.get("document_title", ""),
            "article_number": metadata.get("article_number", ""),
            # "제3편 채권 › 제5장 불법행위"; empty for laws without parts or chapters.
            "section_path": metadata.get("section_path", ""),
            "effective_date": metadata.get("effective_date", ""),
            # Not yet in force: shown as "시행 예정", and the answer must say so.
            "scheduled": is_scheduled(metadata.get("effective_date")),
            "source_path": metadata.get("source_path", ""),
            "source_url": metadata.get("source_url", ""),
            "text": source["text"],
            "authority_type": authority_type,
            # Annexes (별표) the article refers to, whose tables the data does not hold.
            "annexes": annex_references(source["text"]),
        }
        if authority_type == "precedent":
            citation.update(precedent_details(metadata))
            # Opens the precedent view (D-69).
            citation["document_id"] = metadata.get("document_id", "")
        citations.append(citation)
    return citations


# "별표 1", "별표 2의 3", "별표" alone ("별표에 따라"); not "별표시" or "구별표시".
ANNEX = re.compile(r"(?<![가-힣])별표(?:\s*\d+(?:의\s*\d+)?(?!\d)|(?![시지\d]))")


def annex_references(text: str) -> list[str]:
    """The annexes an article's text points to ("별표 1"), once each, in order. The
    corpus holds annexes as a link only (legalize-kr 첨부파일), so the numbers people
    ask for most (층간소음 기준, 과태료 금액) are not in any source: the screen says
    where they are, and the answer must not make them up (prompts.answer_prompt)."""
    return list(dict.fromkeys(re.sub(r"\s+", " ", match.group(0)).strip() for match in ANNEX.finditer(text or "")))


def user_reasons(assessment: TrustAssessment) -> list[str]:
    """Why an answer has low confidence, in words a non-developer can act on
    (reasons.REASONS)."""
    reasons = [text for text in map(user_reason, assessment.reason_codes) if text is not None]
    # The score itself is behind "판단 기준" on screen; say it in words only when
    # no other reason explains the decision.
    if not reasons and any(code["code"] == "below_threshold" for code in assessment.reason_codes):
        reasons.append(UNSURE)
    return reasons


def suggested_questions(results: list[dict[str, Any]]) -> list[str]:
    """Follow-up questions naming the laws and articles that were found."""
    questions: list[str] = []
    for result in sorted(
        results,
        key=lambda item: -AUTHORITY_WEIGHTS.get(item["metadata"].get("authority_type", "web"), 0),
    ):
        metadata = result["metadata"]
        title = metadata.get("document_title", "")
        article = metadata.get("article_number", "")
        if not title or metadata.get("authority_type") == "web":
            continue
        question = (
            f"{title} {article}의 내용은 무엇인가요?"
            if article
            else f"{title} 판결의 요지는 무엇인가요?"
        )
        if question not in questions:
            questions.append(question)
        if len(questions) == MAX_SUGGESTED_QUESTIONS:
            break
    return questions
