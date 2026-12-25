"""Which precedent cites which, read from each precedent's 참조판례 section (D-69).

The index covers only the precedents in our own collection: a case number that no file
of ours carries is kept with cited_document_id NULL, so a count never claims more than
the data holds. It is a separate SQLite file (PRECEDENT_CITATIONS_PATH) so that
scripts/build_graph.py, which rebuilds the graph file, does not drop it.
"""

import re
import sqlite3
from pathlib import Path
from typing import Any, Iterator, NamedTuple

from legal_agentic_rag.chunk_store import ChunkStore
from legal_agentic_rag.citations import precedent_details

REFERENCE_HEADING = "참조판례"
# A case number as ChunkStore reads it from a file name, but not the reporter volume
# of "공1998하1900" or "집36(1)".
CITED_CASE = re.compile(r"(?<![\d공집])(\d{2}|\d{4})([가-힣]{1,4})(\d+)(?!\d)")
CITED_DATE = re.compile(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})")
CITED_COURT = re.compile(r"([가-힣]{1,12}?(?:법원|재판소))")
# How far back from a case number its court and date are looked for.
CONTEXT_CHARS = 80
CHECKPOINT_EVERY = 2000

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS precedent_citations ("
    " citing_document_id TEXT NOT NULL,"
    " cited_case_number TEXT NOT NULL,"
    " cited_date TEXT NOT NULL DEFAULT '',"
    " cited_court TEXT NOT NULL DEFAULT '',"
    " cited_document_id TEXT,"
    " PRIMARY KEY (citing_document_id, cited_case_number, cited_date))",
    "CREATE INDEX IF NOT EXISTS precedent_citations_cited ON precedent_citations (cited_document_id)",
    "CREATE TABLE IF NOT EXISTS citation_counts ("
    " cited_document_id TEXT PRIMARY KEY, citing_documents INTEGER NOT NULL) WITHOUT ROWID",
    # Which precedent a later one overruled (D-73); source is "reference" for a "(변경)"
    # mark in the 참조판례, "body" for a sentence of the judgment itself.
    "CREATE TABLE IF NOT EXISTS precedent_overrulings ("
    " overruled_case_number TEXT NOT NULL,"
    " overruled_date TEXT NOT NULL DEFAULT '',"
    " overruled_court TEXT NOT NULL DEFAULT '',"
    " overruled_document_id TEXT,"
    " overruling_document_id TEXT NOT NULL,"
    " overruling_case_number TEXT NOT NULL DEFAULT '',"
    " overruling_date TEXT NOT NULL DEFAULT '',"
    " source TEXT NOT NULL,"
    " PRIMARY KEY (overruling_document_id, overruled_case_number, overruled_date))",
    "CREATE INDEX IF NOT EXISTS precedent_overrulings_overruled ON precedent_overrulings (overruled_document_id)",
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
)


class CitedCase(NamedTuple):
    case_number: str
    court: str
    date: str


def _strip_heading(text: str) -> str:
    lines = text.splitlines()
    if lines and REFERENCE_HEADING in lines[0] and len(lines[0]) < 20:
        return "\n".join(lines[1:])
    return text


def _cases_with_tails(text: str) -> Iterator[tuple[CitedCase, str]]:
    """Each case number in the text as a CitedCase, with the text that follows it up to
    the next case number (its citation's own tail: "판결(공1980, 12859)(변경), 대법원 1982.")."""
    matches = list(CITED_CASE.finditer(text))
    previous_end = 0
    for index, match in enumerate(matches):
        context = text[max(previous_end, match.start() - CONTEXT_CHARS) : match.start()]
        previous_end = match.end()
        dates = CITED_DATE.findall(context)
        date = "{}-{:02d}-{:02d}".format(*(int(part) for part in dates[-1])) if dates else ""
        courts = CITED_COURT.findall(context)
        following = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        yield CitedCase(match.group(0), courts[-1] if courts else "", date), text[match.end() : following]


def parse_cited_cases(text: str) -> list[CitedCase]:
    """The cases a 참조판례 section lists, with the court and date written before each
    number when there are any ("대법원 2012. 3. 29. 선고 2011다12345 판결")."""
    cited: list[CitedCase] = []
    seen: set[tuple[str, str]] = set()
    for case, _ in _cases_with_tails(_strip_heading(text)):
        if (case.case_number, case.date) not in seen:
            seen.add((case.case_number, case.date))
            cited.append(case)
    return cited


# How a 참조판례 section marks a case the deciding court overruled: "(변경)", "(판례변경)",
# "(본판결로 변경)", and "(폐기)" or "(일부폐기)", the older court's word for it; a few
# put the reporter reference inside, "(공1993하, 3120, 변경)".
OVERRULED_MARK = re.compile(r"\((?:[^()]*,\s*)?(?:판례변경|본판결로\s*변경|변경|일부폐기|폐기)\)")
PARENTHESIS = re.compile(r"\([^()]*\)")
# What may stand between a case number and its "(변경)": the kind of decision and the
# reporter references in parentheses, nothing that starts another citation.
MARK_GAP = re.compile(r"^\s*(?:[가-힣]{0,10}\s*)?$")


def parse_overruled_marks(text: str) -> list[CitedCase]:
    """The cases a 참조판례 section marks "(변경)" or "(폐기)": the deciding court overruled them.

    The mark belongs to the citation just before it ("... 67모19 결정(카 5209)(변경)").
    "(변경 전 상호: ...)" and "(변경없음)" are other words, and a "(변경)" that follows some
    other text than the citation's own tail is not read."""
    marked: list[CitedCase] = []
    for case, tail in _cases_with_tails(_strip_heading(text)):
        mark = OVERRULED_MARK.search(tail)
        if mark and MARK_GAP.match(PARENTHESIS.sub("", tail[: mark.start()])) and case not in marked:
            marked.append(case)
    return marked


# "이 판결의 견해에 배치되는 범위 내에서 이를 모두 변경하기로 한다", "...저촉되는 한도에서 변경한다".
OVERRULING_CLAUSE = re.compile(r"(?:배치|저촉|상반|어긋나|반하)[^\n]{0,50}?(?:범위|한도|부분)[^\n]{0,30}?변경(?:하기로|한다|하며)")
SENTENCE_END = re.compile(r"다\.\s")
MAX_SENTENCE_CHARS = 1500


def parse_overruling_sentences(text: str) -> list[CitedCase]:
    """The cases that a judgment says it changes where they conflict with its view
    ("... 선고 92다32067 판결은 이 판결의 견해에 배치되는 범위에서 이를 변경하기로 한다").

    Only the case numbers written in that same sentence count; a sentence that says "종전
    판결들" without naming them gives nothing. Sentences end at "다. " since dates hold
    periods too."""
    found: list[CitedCase] = []
    for clause in OVERRULING_CLAUSE.finditer(text):
        before = text[max(0, clause.start() - MAX_SENTENCE_CHARS) : clause.start()]
        ends = list(SENTENCE_END.finditer(before))
        sentence = before[ends[-1].end() :] if ends else before
        for case, _ in _cases_with_tails(sentence):
            if case not in found:
                found.append(case)
    return found


def resolve(case: CitedCase, chunk_store: ChunkStore) -> str | None:
    """The document id of the precedent of ours that this citation names, or None.

    A case number is only unique within a court, so a number that several files of ours
    carry is narrowed by the cited date and court, and one that stays ambiguous is left
    unresolved rather than guessed. A court or date that the citation states and the
    file contradicts also leaves it unresolved."""
    candidates = []
    for path in chunk_store.precedent_paths(case.case_number):
        details = precedent_details({"source_path": path})
        if case.date and details["decision_date"] != case.date:
            continue
        if case.court and details["court"] and details["court"] != case.court:
            continue
        document_id = chunk_store.precedent_document_for_path(path)
        if document_id:
            candidates.append(document_id)
    return candidates[0] if len(candidates) == 1 else None


def _reference_rows(chunk_store: ChunkStore, after_path: str) -> Iterator[tuple[str, str, str]]:
    """(document id, source path, text) of each 참조판례 chunk, in source path order."""
    yield from chunk_store.connection.execute(
        "SELECT document_id, source_path, text FROM chunks"
        " WHERE source_path >= ? AND source_path < 'precedent-kr-main0'"
        " AND substr(text, 1, 10) LIKE '%' || ? || '%'"
        " ORDER BY source_path",
        (max(after_path, "precedent-kr-main/"), REFERENCE_HEADING),
    )


def build(
    chunk_store_path: Path, output_path: Path, rebuild: bool = False, log: Any = None
) -> dict[str, int]:
    """Write the citation index; safe to run again, and resumable.

    Progress is committed in batches with the last source path read, so an interrupted run
    carries on from there (the rows are keyed, so the last batch is not counted twice).
    A finished index is left as it is unless rebuild is set."""
    chunk_store = ChunkStore(chunk_store_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(output_path)
    try:
        if rebuild:
            for table in ("precedent_citations", "citation_counts", "precedent_overrulings", "meta"):
                connection.execute(f"DROP TABLE IF EXISTS {table}")
        for statement in SCHEMA:
            connection.execute(statement)
        meta = dict(connection.execute("SELECT key, value FROM meta"))
        if meta.get("complete") != "1":
            checkpoint = meta.get("checkpoint", "")
            read = 0
            for document_id, source_path, text in _reference_rows(chunk_store, checkpoint):
                for case in parse_cited_cases(text):
                    cited_document_id = resolve(case, chunk_store)
                    if cited_document_id == document_id:
                        continue
                    connection.execute(
                        "INSERT OR IGNORE INTO precedent_citations VALUES (?, ?, ?, ?, ?)",
                        (document_id, case.case_number, case.date, case.court, cited_document_id),
                    )
                read += 1
                if read % CHECKPOINT_EVERY == 0:
                    connection.execute("INSERT OR REPLACE INTO meta VALUES ('checkpoint', ?)", (source_path,))
                    connection.commit()
                    if log:
                        log(f"read {read} reference sections")
            connection.execute("DELETE FROM citation_counts")
            connection.execute(
                "INSERT INTO citation_counts SELECT cited_document_id, count(DISTINCT citing_document_id)"
                " FROM precedent_citations WHERE cited_document_id IS NOT NULL GROUP BY cited_document_id"
            )
            connection.execute("INSERT OR REPLACE INTO meta VALUES ('complete', '1')")
            connection.execute("INSERT OR REPLACE INTO meta VALUES ('built_at', datetime('now'))")
            connection.commit()
        if meta.get("overrulings_complete") != "1":
            _build_overrulings(chunk_store, connection, log)
        return stats(connection)
    finally:
        connection.close()


OVERRULING_ROWS = (
    "SELECT document_id, source_path, text FROM chunks"
    " WHERE source_path >= 'precedent-kr-main/' AND source_path < 'precedent-kr-main0'"
    " AND (text LIKE '%변경)%' OR text LIKE '%폐기)%' OR text LIKE '%변경하기로%' OR text LIKE '%변경한다%' OR text LIKE '%변경하며%')"
    " ORDER BY source_path"
)


def overruling_cases(
    chunk_store: ChunkStore, rows: Iterator[tuple[str, str, str]]
) -> dict[str, tuple[str, dict[tuple[str, str], tuple[CitedCase, str]]]]:
    """Per overruling document: (source path, {(case number, date): (case, source)}).

    A "(변경)" mark of a 참조판례 section wins over a sentence of the judgment for the same case."""
    found: dict[str, tuple[str, dict[tuple[str, str], tuple[CitedCase, str]]]] = {}
    for document_id, source_path, text in rows:
        reference = text.lstrip().startswith("## " + REFERENCE_HEADING)
        cases = [(case, "reference") for case in parse_overruled_marks(text)] if reference else []
        cases += [(case, "body") for case in parse_overruling_sentences(text)]
        for case, source in cases:
            _, entries = found.setdefault(document_id, (source_path, {}))
            key = (case.case_number, case.date)
            if key not in entries or (source == "reference" and entries[key][1] == "body"):
                entries[key] = (case, source)
    return found


def _build_overrulings(chunk_store: ChunkStore, connection: sqlite3.Connection, log: Any = None) -> None:
    """Fill precedent_overrulings from scratch (it is small and quick next to the citations)."""
    connection.execute("DELETE FROM precedent_overrulings")
    found = overruling_cases(chunk_store, chunk_store.connection.execute(OVERRULING_ROWS))
    documents = chunk_store.precedent_documents()
    for overruling_id, (source_path, entries) in found.items():
        overruling = precedent_details({"source_path": source_path})
        seen: set[str] = set()
        for case, source in sorted(entries.values(), key=lambda entry: entry[1] != "reference"):
            overruled_id = resolve(case, chunk_store)
            if overruled_id == overruling_id:
                continue
            if overruled_id is not None:
                # A case cannot be overruled by one decided before it.
                decided = precedent_details({"source_path": documents.get(overruled_id, "")})["decision_date"]
                if decided and overruling["decision_date"] and overruling["decision_date"] < decided:
                    continue
                if overruled_id in seen:
                    continue
                seen.add(overruled_id)
            connection.execute(
                "INSERT OR IGNORE INTO precedent_overrulings VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    case.case_number, case.date, case.court, overruled_id, overruling_id,
                    overruling["case_number"], overruling["decision_date"], source,
                ),
            )
    connection.execute("INSERT OR REPLACE INTO meta VALUES ('overrulings_complete', '1')")
    connection.commit()
    if log:
        log("wrote overrulings")


def stats(connection: sqlite3.Connection) -> dict[str, int]:
    one = lambda sql: connection.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "citations": one("SELECT count(*) FROM precedent_citations"),
        "resolved": one("SELECT count(*) FROM precedent_citations WHERE cited_document_id IS NOT NULL"),
        "unresolved": one("SELECT count(*) FROM precedent_citations WHERE cited_document_id IS NULL"),
        "citing_documents": one("SELECT count(DISTINCT citing_document_id) FROM precedent_citations"),
        "cited_documents": one("SELECT count(*) FROM citation_counts"),
        "overrulings": one("SELECT count(*) FROM precedent_overrulings"),
        "overrulings_resolved": one("SELECT count(*) FROM precedent_overrulings WHERE overruled_document_id IS NOT NULL"),
        "overruled_documents": one("SELECT count(DISTINCT overruled_document_id) FROM precedent_overrulings"),
        "overruling_documents": one("SELECT count(DISTINCT overruling_document_id) FROM precedent_overrulings"),
    }


class PrecedentCitations:
    """Read side of the index; None from load() when the file has not been built."""

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    @classmethod
    def load(cls, path: Path | None) -> "PrecedentCitations | None":
        if path is None or not path.is_file():
            return None
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, check_same_thread=False)
        try:
            complete = connection.execute("SELECT value FROM meta WHERE key = 'complete'").fetchone()
        except sqlite3.DatabaseError:
            complete = None
        if not complete:
            connection.close()
            return None
        return cls(connection)

    @property
    def has_overrulings(self) -> bool:
        """False for an index built before overrulings were read: say nothing then."""
        if "_has_overrulings" not in self.__dict__:
            try:
                row = self.connection.execute("SELECT value FROM meta WHERE key = 'overrulings_complete'").fetchone()
            except sqlite3.DatabaseError:
                row = None
            self.__dict__["_has_overrulings"] = bool(row)
        return self.__dict__["_has_overrulings"]

    def overruled_by(self, document_id: str) -> list[dict[str, str]]:
        """Later decisions of ours that overrule this one, newest first (D-73)."""
        if not self.has_overrulings:
            return []
        return [
            {"document_id": row[0], "case_number": row[1], "date": row[2], "source": row[3]}
            for row in self.connection.execute(
                "SELECT overruling_document_id, overruling_case_number, overruling_date, source"
                " FROM precedent_overrulings WHERE overruled_document_id = ? ORDER BY overruling_date DESC",
                (document_id,),
            )
        ]

    def cited_by(self, document_id: str) -> list[str]:
        """Documents of ours that list this one under 참조판례."""
        return [
            row[0]
            for row in self.connection.execute(
                "SELECT DISTINCT citing_document_id FROM precedent_citations WHERE cited_document_id = ?",
                (document_id,),
            )
        ]

    def cites(self, document_id: str) -> list[dict[str, str | None]]:
        """The cases this document lists under 참조판례, ours or not, in written order."""
        return [
            {"case_number": row[0], "date": row[1], "court": row[2], "document_id": row[3]}
            for row in self.connection.execute(
                "SELECT cited_case_number, cited_date, cited_court, cited_document_id"
                " FROM precedent_citations WHERE citing_document_id = ? ORDER BY rowid",
                (document_id,),
            )
        ]
