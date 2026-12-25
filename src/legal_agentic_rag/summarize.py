"""Plain-language summary of an answer already given, for a resident who found it
too long or too legal ("쉽게 요약").

The summary is written from the answer alone: no search, no new sources. A summary
must not say more than the answer did, so any sentence with a number the answer does
not have (a date, an amount, an article) is dropped, as answer_check does for answers."""

import re
from typing import Any

from legal_agentic_rag import llm
from legal_agentic_rag.answer_check import drop_sentences

SYSTEM = (
    "당신은 법률 답변을 법을 잘 모르는 지역 주민에게 쉬운 말로 풀어 주는 도우미입니다. "
    "주어진 답변에 있는 내용만 쓰고, 답변에 없는 사실·숫자·날짜·금액·조문 번호·판례는 절대 더하지 마세요. "
    "답변이 확인할 수 없다고 하거나 유보한 부분은 단정하지 말고 '확인이 필요해요'라고 쓰세요."
)
LAYOUT = (
    "아래 형식으로만 쓰세요. 다른 머리말이나 맺음말은 쓰지 마세요.\n"
    "한 줄 요약: (질문에 대한 답을 한 문장으로)\n"
    "- (꼭 알아야 할 내용 또는 해야 할 일, 기한이 있으면 기한까지. 3~5개)\n"
    "어려운 법률 용어는 쉬운 말로 바꾸고, 꼭 필요한 용어만 괄호 안에 남기세요. "
    "중학생도 이해할 수 있게 짧은 문장으로 쓰고, 인용 표시([1] 같은 것)는 쓰지 마세요."
)
MARKER = re.compile(r"\s*\[\d+\]")
NUMBER = re.compile(r"\d+")
MAX_ANSWER = 20000


def _numbers(text: str) -> set[str]:
    """Each run of digits, without thousands commas and leading zeros: "2027-01-16" and
    "2027년 1월 16일" are the same three numbers. Read as whole tokens ("2027-01-16",
    "2026.10.16"), a summary that only rewrote the answer's deadline lost that sentence."""
    return {match.lstrip("0") or "0" for match in NUMBER.findall(text.replace(",", ""))}


def summarize(client: Any, model: str, answer: str, question: str = "") -> dict[str, Any]:
    """{"summary": text, "dropped": sentences cut for a number not in the answer}."""
    source = MARKER.sub("", answer)[:MAX_ANSWER]
    asked = f"질문: {question.strip()}\n\n" if question.strip() else ""
    text = llm.ask(client, model, f"{asked}답변:\n{source}\n\n{LAYOUT}", SYSTEM, effort=llm.SMALL_EFFORT)
    known = _numbers(source)
    summary, dropped, _ = drop_sentences(MARKER.sub("", text).strip(), lambda sentence: not _numbers(sentence) <= known)
    return {"summary": summary, "dropped": dropped}
