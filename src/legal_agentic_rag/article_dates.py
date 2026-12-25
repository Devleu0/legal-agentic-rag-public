"""When each article of a statute took or takes effect.

A law's front matter has one 시행일자, the date its latest version takes effect, and
every article used to get it. That marked articles nobody changed as "시행 예정"
(최저임금법's 2026-12-08 version changed a few articles; all of them were shown as not yet
in force), and missed changed ones: 근로기준법's version is in force since 2026-10-02,
but its 제13조 already holds wording that takes effect on 2026-12-08.

The text says which amendments touched an article ("<개정 2010.6.4, 2026.4.7>",
"[본조신설 2008.3.21]"), and each amendment's 부칙 says when it takes effect, with the
articles that wait longer named after "다만,". The article's date is the latest of
those starts: an older amendment can start after a newer one (대기환경보전법 제2조:
2024.1.9, 공포 후 3년, after 2025.10.1, 공포한 날). A start that cannot be read leaves
the article with its law's date. Articles with no note keep the law's date unless the
law's latest amendment noted the articles it changed; then they are older and in force.

Wrong in the unsafe direction is an article shown in force before it is, so every
doubt falls back to the law's date, as before.
"""

import calendar
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable

from .parser import _effective_date, _frontmatter, _split_sections

# "<개정 2010.6.4, 2026.4.7>", "<신설 2010.5.25>", "[전문개정 2007.4.11]", "삭제 <2026.4.7>".
AMENDMENT_NOTE = re.compile(r"[<\[](?:개정|신설|전문개정|본조신설|제목개정)\s+([^<>\[\]]+)[>\]]|삭제\s*<([^<>]+)>")
NOTE_DATE = re.compile(r"(\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})")
# "부칙 <제21533호,2026.4.7>", "부칙(형사소송법) <제21857호,2026.8.4>": the second is
# another law's, which amended this one; its "다만," names that law's articles.
SUPPLEMENT = re.compile(r"^부칙(\([^)\n]*\))?\s*<제\s*\d+\s*호\s*,\s*(\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?>", re.M)
# "이 법은 공포 후 6개월이 경과한 날부터 시행한다. 다만, …", with the numbered lines
# that follow it ("다음 각 호의 개정규정은 해당 호에서 정한 날부터 시행한다." "1\. 제7조 …").
COMMENCEMENT = re.compile(r"이\s*(?:법|영|규칙|령|규정)[은는][^\n]*?시행(?:한다|하되)[^\n]*(?:\n\s*\n?[ \t]*\d+\s*\\?\.[^\n]*)*")
# The ways a start is written: "2027년 1월 1일(부터)", "공포 후 1년 6개월이 경과한 날",
# "공포한 날부터", "공포일부터"; list items under "다음 각 호" leave out "부터".
FIXED_DAY = re.compile(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
AFTER_PERIOD = re.compile(
    r"공포\s*(?:일\s*)?(?:후|부터)\s*(?:(\d+)\s*년)?\s*(?:(\d+)\s*개월)?\s*(?:(\d+)\s*일)?\s*(?:이|가)?\s*(?:경과한|지난|되는|된)\s*날"
)
ON_PROMULGATION = re.compile(r"공포\s*(?:한\s*날|일)\s*(?:부터|로부터)")
# Where one exception ends and the next begins: "…부터 시행하고,", or a new list line.
CLAUSE_END = re.compile(r"시행(?:하고|하며|한다)\s*,?|\n")
# What follows an article number when only part of it is meant.
PART_OF_ARTICLE = re.compile(r"\s*(?:제\d+\s*(?:항|호)|후단|전단|단서|본문|각\s*호\s*외|[(（][^)）]*(?:한정|제외))")
# An amendment this long before the law's latest is taken to be in force when its own
# start cannot be read (the longest waits seen are "공포 후 3년").
LONG_PAST_MONTHS = 72
ARTICLE_REF = re.compile(r"(부칙\s*)?제(\d+)조(?:의(\d+))?(?:\s*부터\s*제(\d+)조\s*까지)?")

SCHEMA = """
CREATE TABLE article_dates (
    source_path TEXT NOT NULL,
    article_number TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    PRIMARY KEY (source_path, article_number)
)
"""


def is_scheduled(effective_date: str | None, today: str | None = None) -> bool:
    """A version that takes effect after today. The corpus keeps one version per law,
    the latest promulgated, so for some articles the only text on hand is one not yet
    in force (근로기준법 제13조, from 2026-12-08)."""
    return bool(effective_date) and effective_date > (today or date.today().isoformat())


def _date(year: str, month: str, day: str) -> date | None:
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def _add_months(start: date, months: int) -> date:
    month = start.month - 1 + months
    year, month = start.year + month // 12, month % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def _first_day(text: str, promulgated: date) -> tuple[date | None, int]:
    """The first start the text names, and where it is (-1 when none)."""
    found = [
        match
        for match in (FIXED_DAY.search(text), AFTER_PERIOD.search(text), ON_PROMULGATION.search(text))
        if match and (match.re is not AFTER_PERIOD or any(match.groups()))
    ]
    if not found:
        return None, -1
    first = min(found, key=lambda match: match.start())
    if first.re is FIXED_DAY:
        return _date(*first.groups()), first.start()
    if first.re is ON_PROMULGATION:
        return promulgated, first.start()
    years, months, days = (int(group or 0) for group in first.groups())
    # The period runs from the day after promulgation (민법 제157조) and the law starts
    # the day after it ends: 2019.1.15 + 6개월 → 2019.7.16; 4.30 + 6개월 → 11.1.
    start = promulgated + timedelta(days=1)
    return _add_months(start, years * 12 + months) + timedelta(days=days), first.start()


def commencement_day(text: str, promulgated: date) -> date | None:
    return _first_day(text, promulgated)[0]


def article_refs(text: str) -> dict[str, bool]:
    """Articles a clause names ("제13조", "제44조의4", "제103조부터 제105조까지"), each
    with whether only part of it is meant ("제15조제1항 후단", "제46조(제1항 … 제외한다)").
    Not the 부칙's own ("부칙 제16조제24항"), nor another amending act's ("법률 제20592호
    약사법 일부개정법률 제47조의3제4항")."""
    refs: dict[str, bool] = {}
    for match in ARTICLE_REF.finditer(text):
        supplement, first, branch, last = match.groups()
        if supplement or "개정법률" in text[: match.start()]:
            continue
        partial = bool(PART_OF_ARTICLE.match(text, match.end()))
        if last and not branch:
            names = [f"제{number}조" for number in range(int(first), int(last) + 1)]
        else:
            names = [f"제{first}조" + (f"의{branch}" if branch else "")]
        for name in names:
            refs[name] = refs.get(name, False) or partial
    return refs


def commencement(text: str, promulgated: date) -> tuple[date | None, dict[str, date]]:
    """A 부칙's start day, and the day of each article its "다만," names: "제13조의
    개정규정은 공포 후 8개월이 경과한 날부터 시행하고", "제12조는 2027년 7월 1일부터",
    or a list line "1. 제7조의 개정규정: 2027년 7월 1일"."""
    match = COMMENCEMENT.search(text)
    if not match:
        return None, {}
    main, _, rest = match.group(0).partition("다만")
    base = commencement_day(main, promulgated)
    exceptions: dict[str, date] = {}
    for clause in CLAUSE_END.split(rest):
        day, where = _first_day(clause, promulgated)
        if not day:
            continue
        for ref, partial in article_refs(clause[:where]).items():
            if partial:
                # The rest of the article starts with the 부칙, so a part's earlier
                # day says nothing about it; a later one holds the article back.
                if base is None:
                    continue
                day_for_article = max(day, base)
            else:
                day_for_article = day
            exceptions[ref] = max(day_for_article, exceptions.get(ref, day_for_article))
    return base, exceptions


# (promulgation day, the law's own 부칙, start day, articles named after "다만," with their days)
Start = tuple[date, bool, date | None, dict[str, date]]


def supplements(text: str) -> list[Start]:
    found: list[Start] = []
    heads = list(SUPPLEMENT.finditer(text))
    for index, head in enumerate(heads):
        promulgated = _date(*head.groups()[1:])
        if promulgated is None:
            continue
        end = heads[index + 1].start() if index + 1 < len(heads) else len(text)
        base, exceptions = commencement(text[head.end() : end], promulgated)
        own = head.group(1) is None
        found.append((promulgated, own, base, exceptions if own else {}))
    return found


def amendment_days(text: str) -> set[date]:
    return {
        day
        for note in AMENDMENT_NOTE.finditer(text)
        for day in (_date(*parts) for parts in NOTE_DATE.findall(note.group(1) or note.group(2)))
        if day
    }


def _day(text: str | None) -> date | None:
    return _date(*text.split("-")) if text and text.count("-") == 2 else None


def document_dates(content: str, path: Path | None = None) -> dict[str, str]:
    """Article number -> effective date ("" when in force before the law's latest
    amendment, with no date to show) for the articles whose date is known."""
    metadata, body = _frontmatter(content, path or Path("<text>"))
    law_date = _effective_date(metadata)
    promulgated = _day(str(metadata.get("공포일자") or ""))
    sections = _split_sections(body)
    starts = supplements("\n".join(text for heading, _, text, _ in sections if "부칙" in heading))
    articles: dict[str, set[date]] = {}
    for heading, article, text, _ in sections:
        if article and "부칙" not in heading:
            articles.setdefault(re.sub(r"\s+", "", article), set()).update(amendment_days(text))
    # The latest amendment noted the articles it changed, so the others predate it.
    noted_latest = promulgated is not None and any(promulgated in days for days in articles.values())
    dates: dict[str, str] = {}
    for number, amended in articles.items():
        day = _article_day(number, amended, starts, promulgated, law_date, noted_latest)
        # The law's own 부칙 names the articles it changes, even ones the text has no
        # note for (근로기준법 제44조의4, added 2026.4.7, from 2027-01-01).
        latest = max(amended, default=None)
        named = [
            exceptions[number]
            for when, _, _, exceptions in starts
            if number in exceptions and (when in amended or latest is None or when > latest)
        ]
        # An article whose start could not be read keeps None, so its law's date.
        if named and (max(named).isoformat() > day if day is not None else not amended):
            day = max(named).isoformat()
        # No note says which articles the latest amendment changed (산업재해보상보험법's
        # of 2026.9.29 has none), so any of them may wait for the law's date.
        if not noted_latest and day is not None and law_date and day < law_date:
            day = None
        if day is not None:
            dates[number] = day
    return dates


def _article_day(
    number: str,
    amended: set[date],
    starts: list[Start],
    promulgated: date | None,
    law_date: str,
    noted_latest: bool,
) -> str | None:
    """The latest start among the amendments that touched the article; None (the
    law's date) when one of them cannot be read."""
    if not amended:
        return "" if noted_latest else None
    days: list[str] = []
    for when in amended:
        found = [(base, exceptions) for day, _, base, exceptions in starts if day == when]
        named = [exceptions[number] for _, exceptions in found if number in exceptions]
        if when == promulgated and law_date:
            # The law's own date is the latest amendment's start, and is right where a
            # 부칙 is cut short ("다만, … <생략> … 부칙 제4조는 2027년 3월 11일부터").
            # Two laws amending it that day: the later start, to be safe.
            others = [day.isoformat() for base, _ in found for day in [base] if day] if len(found) > 1 else []
            days.append(max([day.isoformat() for day in named] or [law_date, *others]))
            continue
        bases = [exceptions.get(number, base) for base, exceptions in found]
        if not bases or any(day is None for day in bases):
            # No 부칙 that day, or one whose start cannot be read ("대통령령으로 정하는 날").
            # Laws wait a few years at most, so one long before the latest amendment
            # is in force; a recent one leaves the article with its law's date.
            if promulgated and _add_months(when, LONG_PAST_MONTHS) <= promulgated:
                days.append(when.isoformat())
                continue
            return None
        days.append(max(bases).isoformat())
    return max(days)


def build(raw_root: Path, paths: Iterable[Path], output: Path) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.unlink(missing_ok=True)
    connection = sqlite3.connect(temporary)
    connection.execute(SCHEMA)
    count = 0
    for path in paths:
        relative = path.relative_to(raw_root).as_posix()
        try:
            dates = document_dates(path.read_text(encoding="utf-8", errors="replace"), path)
        except (OSError, ValueError):
            continue
        connection.executemany(
            "INSERT OR REPLACE INTO article_dates VALUES (?, ?, ?)",
            [(relative, number, day) for number, day in dates.items()],
        )
        count += len(dates)
    connection.commit()
    connection.close()
    temporary.replace(output)
    return count


class ArticleDates:
    """Looks up an article's date; a missing or unreadable file means every article
    keeps its law's."""

    def __init__(self, path: Path):
        self.connection = (
            sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, check_same_thread=False)
            if path.is_file()
            else None
        )

    def get(self, source_path: str, article_number: str) -> str | None:
        if self.connection is None or not article_number:
            return None
        try:
            row = self.connection.execute(
                "SELECT effective_date FROM article_dates WHERE source_path = ? AND article_number = ?",
                (source_path, article_number),
            ).fetchone()
        except sqlite3.Error:
            return None
        return row[0] if row else None
