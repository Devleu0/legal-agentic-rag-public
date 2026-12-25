"""Dates and amounts in an answer that nothing backs.

A deadline or a sum is where a wrong answer costs a person most: "2026년 1월 15일까지
구제신청" (already past), "보증금 반환 소송은 3년 이내" (it is ten). The answer model
may write a date or an amount only when it comes from the person's facts, from what
code computed (periods, deadlines, notice and severance pay) or from the sources.
Anything else is unverified: the answer is rewritten once without it, and whatever
remains is flagged on screen.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from legal_agentic_rag.case import _won

# A full date in any common form, or "1월 16일" (a bare "3.5" is not a date).
_DATE = re.compile(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})|(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_AMOUNT = re.compile(r"\d[\d,]*(?:\.\d+)?\s*(?:억|천만|백만|만|천)?(?:\s*\d[\d,]*\s*(?:천만|백만|만|천))*\s*원")
_DIGITS = re.compile(r"\d[\d,]{3,}")


def dates_in(text: str) -> list[tuple[int | None, int, int]]:
    """(year or None, month, day) for every date written in the text."""
    found = []
    for match in _DATE.finditer(text or ""):
        year, month, day = match.groups()[:3] if match.group(1) else (None, *match.groups()[3:])
        if 1 <= int(month) <= 12 and 1 <= int(day) <= 31:
            found.append((int(year) if year else None, int(month), int(day)))
    return found


def amounts_in(text: str) -> list[int]:
    """Won amounts written in the text: "2,500,000원", "250만 원", "1억 2천만원"."""
    found = []
    for match in _AMOUNT.finditer(text or ""):
        value = _won(match.group(0).replace(" ", ""))
        if value:
            found.append(int(value))
    return found


def _label(day: tuple[int | None, int, int]) -> str:
    year, month, number = day
    return f"{year}-{month:02d}-{number:02d}" if year else f"{month}월 {number}일"


@dataclass
class NumberCheck:
    dates: list[str] = field(default_factory=list)  # "2026-01-15", "1월 15일"
    amounts: list[int] = field(default_factory=list)

    @property
    def unverified(self) -> list[str]:
        return [*self.dates, *(f"{amount:,}원" for amount in self.amounts)]

    def to_dict(self) -> dict[str, Any]:
        return {"unverified": self.unverified}


def _decision_dates(sources: list[dict[str, Any]]) -> list[str]:
    """The decision dates of the precedents among the sources, as the answer prompt
    heads them (prompts.source_heading): they come from the file name, not the
    text, and counted as unbacked they had 17 of 19 answers rewritten and the dates
    taken out again (2026-11-12, data/eval/klac/grades/compare_20261112/ours_v2.jsonl)."""
    from legal_agentic_rag.citations import precedent_details  # citations imports retrieval and trust

    dates = []
    for source in sources:
        metadata = source.get("metadata") or {}
        if metadata.get("authority_type") == "precedent":
            day = precedent_details(metadata)["decision_date"]
            if day:
                dates.append(day)
    return dates


def check_numbers(answer: str, facts: list[str], sources: list[dict[str, Any]], today: str | None = None) -> NumberCheck:
    """Dates and amounts in the answer found in none of: the fact lines (the person's
    own words and facts, and the computed periods, deadlines and amounts), the
    sources' text, today. A date written without its year counts when its month and day match."""
    backing = "\n".join([*facts, *(source.get("text") or "" for source in sources), *_decision_dates(sources)])
    known_days = set(dates_in(backing)) | {tuple(int(part) for part in (today or date.today().isoformat()).split("-"))}
    # Fact lines write dates as 2026-10-16 and money as bare digits ("보증금: 200000000").
    known_full = {day for day in known_days if day[0]}
    known_month_day = {(month, number) for _, month, number in known_days}
    known_amounts = set(amounts_in(backing)) | {int(digits.replace(",", "")) for digits in _DIGITS.findall(backing)}
    unverified_dates = [
        _label(day)
        for day in dict.fromkeys(dates_in(answer))
        if (day not in known_full if day[0] else (day[1], day[2]) not in known_month_day)
    ]
    unverified_amounts = [amount for amount in dict.fromkeys(amounts_in(answer)) if amount not in known_amounts]
    return NumberCheck(unverified_dates, unverified_amounts)
