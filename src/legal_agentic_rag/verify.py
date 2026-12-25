"""Ask a small model which retrieved sources actually answer the question.

Similarity alone cannot tell "근로기준법 제26조 (해고의 예고)" from an agency's duty
roster rule for "회사가 직원을 해고하려면 며칠 전에 미리 알려야 하나요?": the
statute is written in formal legal language and sits further from the everyday
question than the rule does. A reader can, so one short call reads an excerpt of
each top source and names the ones that state the rule, requirement or effect the
question asks about.

The reader must quote, from the excerpt, the sentence that answers, and code checks
the quote is really there. Asked only to name sources, it passed a look-alike article
("관련 있다") 8 times in 22 wrong answers (docs/evaluation/missed-but-answered.md):
the same law's scope article for its definitions, a neighbouring article for the one
asked. A source it cannot quote from does not count.

In a case (case.py) the question is the person's story ("사장님이 어제 문자로 내일부터
나오지 말래요"), which asks nothing a source can answer on its own; the reader then also
gets the facts the person confirmed and the rules' findings, so it reads the story as
"what applies to me" and can pick the articles those findings rest on. Without them it
passed 근로기준법 제23·27·28조 in 3 of 15 tries (live test of 2026-10-30;
see docs/decisions.md, 옛 자료 찾기).
"""

import json
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from legal_agentic_rag import llm

# Eight left the closest articles of the rewording's laws (retrieval.scoped_results)
# unread when the guesses and search hits filled the places (2026-11-04 analysis, 2.2).
MAX_SOURCES = 10
EXCERPT_CHARS = 500
# A long article is cut to its paragraphs (①, ② …) closest to the question instead of its
# first 500 letters: KLAC questions withheld or graded 1-3 had the article KLAC cites in
# front of the reader 35 times and 22 of them were cut before the paragraph that answers
# (주택임대차보호법 제3조 805 letters, 제3조의2 1,726, 제3조의3 1,471: KLAC-016, -085,
# -141 ask about 제3조의3 제5항; data/eval/klac/grades/diagnosis_20261107.jsonl).
PARAGRAPH_EXCERPT_CHARS = 1500
# 1-10 and their circled forms start an article's paragraphs.
PARAGRAPH_START = re.compile(r"(?=[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳])")
# An ordinance's answer is often an item well into its article (지원 대상 1호, 2호 …):
# cut at 500, 5 of 37 ordinance questions had the right article and no sentence to quote.
ORDINANCE_EXCERPT_CHARS = 900

PROMPT = """당신은 한국 법률 근거를 엄격하게 검토합니다. 사용자의 질문과 법령·판례 발췌가 주어집니다.
질문에 대한 답을 그 발췌만 보고 말할 수 있는 경우에만 근거로 고르세요. JSON으로만 답하세요:
{"supporting": [{"n": 번호, "quote": "질문의 답이 되는 발췌 속 문장"}, ...]}
- quote에는 질문이 묻는 규칙·요건·기간·금액·결론을 말하는 문장을 발췌에서 한 글자도 고치지 말고 그대로 옮기세요. 그런 문장을 옮길 수 없으면 그 자료는 근거가 아닙니다.
- 근거: 질문이 묻는 바로 그 규칙·요건·기간·금액·절차·효과를 발췌가 직접 정하거나 판단한 경우.
- 질문에 지역(시·군·구), 기관, 법령, 사건이 나오면 같은 지역·기관·법령·사건의 자료만 근거입니다. 다른 지역의 조례, 다른 기관의 규정, 다른 법령은 내용이 비슷해도 근거가 아닙니다.
- 질문이 일반인의 상황(근로, 임대차, 가족, 손해배상 등)이면 특정 기관·지역·직군의 내부 규정은 근거가 아닙니다. 법률·시행령·판례를 보세요.
- 주제나 낱말만 비슷하거나, 같은 법의 다른 조문이거나, 질문과 다른 쟁점이면 근거가 아닙니다.
- "이 사람의 사정"이 주어지면, 질문은 그 사정에서 이 사람에게 어떤 규칙이 적용되고 무엇을 할 수 있는지 묻는 것입니다. 그 사정에 적용되는 요건·효과·기간·절차를 정한 발췌가 근거입니다. 사정에 맞지 않는 예외 규정(예: 사정과 다른 근속 기간·인원의 경우)은 근거가 아닙니다.
- 확실하지 않으면 넣지 마세요. 해당하는 것이 없으면 빈 목록으로 답하세요."""

HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s+")
# A quote shorter than this says nothing ("제26조", "해고").
MIN_QUOTE_CHARS = 8
# Compared without spacing and markup: the excerpt has "**①**", the quote may not.
_NOISE = re.compile(r"[\s*\\#·ㆍ「」『』\"'“”‘’()（）\[\].,]")
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Verification:
    """Which of the checked sources answer the question; checked is empty when the
    check did not run (no sources, or the model call failed)."""

    supporting: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)
    # The sentence each supporting source was quoted for (chunk id -> quote).
    quotes: dict[str, str] = field(default_factory=dict)
    # There were sources to read and the reading could not be had (the call failed or its
    # reply was not the JSON asked for, twice). Not the same as "nothing answers": the
    # score alone often stands at 0.8 without a reading, so trust caps the score
    # (trust.NOT_VERIFIED_CAP): the answer goes out with the low-confidence warning (D-26).
    failed: bool = False

    @property
    def ran(self) -> bool:
        return bool(self.checked)

    def to_dict(self) -> dict[str, Any]:
        return {
            "supporting": list(self.supporting),
            "checked": list(self.checked),
            "quotes": dict(self.quotes),
            "failed": self.failed,
        }


def _bigrams(text: str) -> set[str]:
    plain = re.sub(r"[^가-힣0-9A-Za-z]", "", text)
    return {plain[i : i + 2] for i in range(len(plain) - 1)}


def _closest_paragraphs(body: str, question: str, limit: int) -> str:
    """The article's first paragraph, then the paragraphs sharing the most two-letter
    pieces with the question, in the article's order, within limit letters; "…" marks
    what was left out. A body without numbered paragraphs is cut at limit."""
    paragraphs = [part.strip() for part in PARAGRAPH_START.split(body) if part.strip()]
    # Markup before ① ("**") is not a paragraph of its own.
    if len(paragraphs) > 1 and len(_bigrams(paragraphs[0])) < 2:
        markup = paragraphs.pop(0)
        paragraphs[0] = f"{markup}{paragraphs[0]}"
    if len(paragraphs) < 2 or not question:
        return body[:limit]
    wanted = _bigrams(question)
    # The first two paragraphs usually hold the rule (제3조의2 ② 우선변제권) and are kept;
    # the rest go by shared pieces per square root of length, so a long list of items
    # does not crowd out a short paragraph that answers (제3조의3 ⑤).
    kept_first = 2 if len(paragraphs) > 2 and len(paragraphs[0]) + len(paragraphs[1]) <= limit else 1
    ranked = sorted(
        range(kept_first, len(paragraphs)),
        key=lambda i: -len(_bigrams(paragraphs[i]) & wanted) / max(len(paragraphs[i]), 1) ** 0.5,
    )
    keep, used = set(range(kept_first)), sum(len(paragraphs[i]) for i in range(kept_first))
    for index in ranked:
        if used + len(paragraphs[index]) <= limit:
            keep.add(index)
            used += len(paragraphs[index])
    if used > limit:  # the first paragraph alone is longer
        return body[:limit]
    parts, last = [], -1
    for index in sorted(keep):
        if last >= 0 and index != last + 1:
            parts.append("…")
        parts.append(paragraphs[index])
        last = index
    if last != len(paragraphs) - 1:
        parts.append("…")
    return " ".join(parts)


def excerpt(source: dict[str, Any], question: str = "") -> str:
    metadata = source.get("metadata", {})
    lines = source.get("text", "").splitlines()
    heading = HEADING_LINE.sub("", lines[0]).strip() if lines and HEADING_LINE.match(lines[0]) else ""
    body = " ".join(line.strip() for line in (lines[1:] if heading else lines) if line.strip())
    title = " ".join(part for part in (metadata.get("document_title", ""), heading) if part)
    if metadata.get("authority_type") == "ordinance":
        return f"{title}\n{body[:ORDINANCE_EXCERPT_CHARS]}"
    if len(body) <= EXCERPT_CHARS:
        return f"{title}\n{body}"
    return f"{title}\n{_closest_paragraphs(body, question, PARAGRAPH_EXCERPT_CHARS)}"


def candidates(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The sources worth checking: the first MAX_SOURCES that are not web results."""
    return [s for s in sources if s.get("metadata", {}).get("authority_type") != "web"][:MAX_SOURCES]


# Notes inside an article's text that a reader leaves out when it quotes across them:
# "… 다음 각 호와 같다. <개정 2008.2.5, 2013.3.23> 1. 제1종가축전염병 …".
_NOTE = re.compile(r"<[^<>]{0,200}>")
# Where a quote may be cut into pieces: after a sentence, before a numbered item.
_PIECE = re.compile(r"(?<=다)\.\s*|\s(?=\d+\\?\.\s)")
# Letters a quote's pieces may skip between them once notes are gone: an item number.
MAX_GAP = 12
# Changes to how sources are shown or quotes checked, so cached checks
# (scripts/evaluate_trust.py) are redone.
QUOTE_RULE = 6
# Readings tried before the check counts as failed.
ATTEMPTS = 2


def _plain(text: str) -> str:
    """Without notes, spacing and markup, and in one Unicode form: statutes write some
    hanja as compatibility characters (U+F901 in "갱신거절(更新拒絶)") and a model copies
    them as the ordinary ones (U+66F4), which look the same and compare unequal. The
    reader quoted 주택임대차보호법 제6조 letter for letter and the quote was thrown out,
    so "갱신 거절은 언제까지 알려야 하나요?" was withheld three times in three (2026-11-10);
    1,687 statute chunks hold such characters."""
    return _NOISE.sub("", _NOTE.sub("", unicodedata.normalize("NFKC", text)))


def quoted_in(quote: str, excerpt: str) -> bool:
    """The quote is in the excerpt, spacing, markup and inline notes aside; or, when it
    runs across a note or an item number the excerpt has between its sentences, its
    sentence-sized pieces are, in order and close together. Pieces found far apart could
    join a list's opening to an item of another list ("지원 대상은 다음 각 호와 같다. 1.
    공무원", where 공무원 is under 제외)."""
    plain, source = _plain(quote), _plain(excerpt)
    if len(plain) < MIN_QUOTE_CHARS:
        return False
    if plain in source:
        return True
    pieces = [piece for piece in (_plain(piece) for piece in _PIECE.split(quote)) if piece]
    if len(pieces) < 2 or any(len(piece) < 4 for piece in pieces):
        return False
    start = source.find(pieces[0])
    while start >= 0:
        end = start + len(pieces[0])
        for piece in pieces[1:]:
            found = source.find(piece, end)
            if found < 0 or found - end > MAX_GAP:
                break
            end = found + len(piece)
        else:
            return True
        start = source.find(pieces[0], start + 1)
    return False


def parse_verification(content: str | None, checked: list[str], excerpts: list[str] | None = None) -> Verification:
    """The sources the reader picked. With excerpts (the text it was shown, in order),
    only those it quoted a real sentence of: the quote, without spacing and markup, must
    be in the excerpt. Without them (old answers), the numbers alone."""
    try:
        data = json.loads(content or "")
    except json.JSONDecodeError:
        return Verification()
    picks = data.get("supporting") if isinstance(data, dict) else None
    if not isinstance(picks, list):
        return Verification()
    supporting: list[str] = []
    quotes: dict[str, str] = {}
    for pick in picks:
        number, quote = (pick.get("n"), str(pick.get("quote") or "")) if isinstance(pick, dict) else (pick, "")
        if not isinstance(number, int) or not 1 <= number <= len(checked) or checked[number - 1] in supporting:
            continue
        if excerpts is not None:
            if not quoted_in(quote, excerpts[number - 1]):
                continue
            quotes[checked[number - 1]] = quote.strip()
        supporting.append(checked[number - 1])
    return Verification(supporting=supporting, checked=checked, quotes=quotes)


def verify(
    question: str, sources: list[dict[str, Any]], client: Any, model: str, facts: list[str] | None = None
) -> Verification:
    """One small-model call, tried again once when it fails or its reply is not the JSON
    asked for. Still without a reading, the result says so (failed) and trust caps the
    score: the request does not error, and the answer carries the low-confidence warning.
    facts are a case's confirmed facts and findings (case.fact_lines, plan.fact_lines)."""
    checked = candidates(sources)
    if not checked:
        return Verification()
    excerpts = [excerpt(source, question) for source in checked]
    listing = "\n\n".join(f"[{number}] {text}" for number, text in enumerate(excerpts, start=1))
    situation = "\n\n이 사람의 사정:\n" + "\n".join(f"- {line}" for line in facts) if facts else ""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            reply = llm.ask_json(client, model, f"질문: {question}{situation}\n\n발췌:\n{listing}", PROMPT)
        except Exception as error:  # the request must not fail because the check did
            logger.warning("Source verification failed (try %d): %s", attempt, type(error).__name__)
            continue
        if _readable(reply):
            return parse_verification(reply, [source["id"] for source in checked], excerpts)
        logger.warning("Source verification reply was not the JSON asked for (try %d)", attempt)
    return Verification(failed=True)


def _readable(reply: str | None) -> bool:
    """The reply is the JSON asked for: an object with a list under "supporting"."""
    try:
        data = json.loads(reply or "")
    except json.JSONDecodeError:
        return False
    return isinstance(data, dict) and isinstance(data.get("supporting"), list)
