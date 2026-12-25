import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .article_dates import ArticleDates

SHORT_BODY_CHARS = 30
HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s+")
# A case number: year, case type code, serial ("2019다12345", "64므4").
CASE_NUMBER = re.compile(r"(\d{2}|\d{4})([가-힣]{1,4})(\d+)")
# Codes behind fewer cases ("부", "보") are left out: they read as ordinary words.
MIN_CASE_CODE_COUNT = 50

SCHEMA = """
CREATE TABLE chunks (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    document_title TEXT NOT NULL,
    authority_type TEXT NOT NULL,
    source_path TEXT NOT NULL,
    article_number TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    text TEXT NOT NULL,
    body_len INTEGER NOT NULL,
    is_short INTEGER NOT NULL,
    duplicate_of TEXT,
    metadata_json TEXT NOT NULL
)
"""

INDEXES = (
    "CREATE INDEX chunks_title_article ON chunks (document_title, article_number)",
    "CREATE INDEX chunks_source_path ON chunks (source_path)",
)


# Document and chunk counts per source type for the "what is searched" card.
# latest_effective_date skips dates after the build, i.e. laws not yet in force.
STATS = """
CREATE TABLE stats AS
SELECT authority_type,
       count(DISTINCT document_id) AS documents,
       count(*) AS chunks,
       max(CASE WHEN effective_date != '' AND effective_date <= date('now') THEN effective_date END)
           AS latest_effective_date,
       datetime('now') AS built_at  -- UTC
FROM chunks
GROUP BY authority_type
"""


def write_stats(connection: sqlite3.Connection) -> None:
    connection.execute("DROP TABLE IF EXISTS stats")
    connection.execute(STATS)
    connection.commit()


def chunk_body(text: str) -> str:
    """Return chunk text without its leading Markdown heading line."""
    lines = text.splitlines()
    if lines and HEADING_LINE.match(lines[0]):
        return "\n".join(lines[1:]).strip()
    return text.strip()


def build_chunk_store(chunks: Iterable[dict[str, Any]], path: Path) -> int:
    """Write chunks to a new SQLite store, flagging short and duplicate bodies.

    A chunk is short when its body (text after the heading line) has fewer than
    SHORT_BODY_CHARS characters. A non-short chunk whose body exactly matches an
    earlier chunk's body records that chunk's id in duplicate_of.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.unlink(missing_ok=True)
    connection = sqlite3.connect(temporary_path)
    connection.execute(SCHEMA)
    first_by_hash: dict[bytes, str] = {}
    count = 0
    batch: list[tuple[Any, ...]] = []
    for chunk in chunks:
        metadata = chunk["metadata"]
        body = chunk_body(chunk["text"])
        is_short = len(body) < SHORT_BODY_CHARS
        duplicate_of = None
        if not is_short:
            digest = hashlib.blake2b(body.encode("utf-8"), digest_size=16).digest()
            duplicate_of = first_by_hash.setdefault(digest, chunk["id"])
            if duplicate_of == chunk["id"]:
                duplicate_of = None
        batch.append(
            (
                chunk["id"],
                metadata["document_id"],
                metadata["document_title"],
                metadata["authority_type"],
                metadata["source_path"],
                metadata.get("article_number", ""),
                metadata.get("effective_date", ""),
                chunk["text"],
                len(body),
                int(is_short),
                duplicate_of,
                json.dumps(metadata, ensure_ascii=False),
            )
        )
        if len(batch) >= 10_000:
            count += _insert(connection, batch)
            batch.clear()
    count += _insert(connection, batch)
    for statement in INDEXES:
        connection.execute(statement)
    connection.commit()
    write_stats(connection)
    connection.close()
    temporary_path.replace(path)
    return count


def _insert(connection: sqlite3.Connection, rows: list[tuple[Any, ...]]) -> int:
    before = connection.total_changes
    connection.executemany(
        "INSERT OR IGNORE INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    return connection.total_changes - before


class ChunkStore:
    def __init__(self, path: Path, article_dates: Path | None = None):
        if not path.is_file():
            raise FileNotFoundError(f"Chunk store not found: {path}")
        self.connection = sqlite3.connect(
            f"file:{path.as_posix()}?mode=ro", uri=True, check_same_thread=False
        )
        self.connection.row_factory = sqlite3.Row
        # Each statute article's own effective date (article_dates.py); without the
        # file, every article keeps its law's.
        self.article_dates = ArticleDates(article_dates) if article_dates else None

    def _record(self, row: sqlite3.Row) -> dict[str, Any]:
        record = _record(row)
        if self.article_dates is not None:
            metadata = record["metadata"]
            day = self.article_dates.get(metadata.get("source_path", ""), metadata.get("article_number", ""))
            if day is not None:
                metadata["law_effective_date"] = metadata.get("effective_date", "")
                metadata["effective_date"] = day
        return record

    def get(self, ids: list[str]) -> list[dict[str, Any]]:
        if not ids:
            return []
        rows = {
            row["id"]: row
            for offset in range(0, len(ids), 500)
            for row in self.connection.execute(
                "SELECT * FROM chunks WHERE id IN ("
                + ",".join("?" * len(ids[offset : offset + 500]))
                + ")",
                ids[offset : offset + 500],
            )
        }
        return [self._record(rows[chunk_id]) for chunk_id in ids if chunk_id in rows]

    def find_article(
        self, document_title: str, article_number: str
    ) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM chunks WHERE document_title = ? AND article_number = ?"
            " ORDER BY source_path, rowid",
            (document_title, article_number),
        )
        return [self._record(row) for row in rows]

    def law_article_ids(self, document_title: str, max_articles: int = 2000) -> list[str]:
        """Ids of a law's article chunks (heading-only and "삭제" ones left out), in
        document order, for ranking a whole law against a question
        (retrieval.find_scoped_articles). A law with more articles than max_articles
        (a code) is read only that far. Kept after the first read."""
        cache = self.__dict__.setdefault("_law_articles", {})
        if document_title not in cache:
            rows = self.connection.execute(
                "SELECT id FROM chunks WHERE document_title = ? AND is_short = 0 AND article_number != ''"
                " ORDER BY source_path, rowid LIMIT ?",
                (document_title, max_articles),
            )
            cache[document_title] = [row["id"] for row in rows]
        return cache[document_title]

    def summaries(self, ids: list[str]) -> list[dict[str, Any]]:
        """Id, document id, source type and metadata without the text, for long id lists."""
        return [
            {
                "id": row["id"],
                "document_id": row["document_id"],
                "authority_type": row["authority_type"],
                "metadata": json.loads(row["metadata_json"]),
            }
            for offset in range(0, len(ids), 500)
            for row in self.connection.execute(
                "SELECT id, document_id, authority_type, metadata_json FROM chunks WHERE id IN ("
                + ",".join("?" * len(ids[offset : offset + 500]))
                + ")",
                ids[offset : offset + 500],
            )
        ]

    def existing(self, ids: list[str]) -> set[str]:
        """The ids that are in the store."""
        return {
            row["id"]
            for offset in range(0, len(ids), 500)
            for row in self.connection.execute(
                "SELECT id FROM chunks WHERE id IN ("
                + ",".join("?" * len(ids[offset : offset + 500]))
                + ")",
                ids[offset : offset + 500],
            )
        }

    def document_types(self, ids: list[str]) -> list[tuple[str, str]]:
        """(document id, source type) per chunk id found; no text or metadata parsed,
        for counting the thousands of chunks that can cite one article."""
        return [
            (row["document_id"], row["authority_type"])
            for offset in range(0, len(ids), 500)
            for row in self.connection.execute(
                "SELECT document_id, authority_type FROM chunks WHERE id IN ("
                + ",".join("?" * len(ids[offset : offset + 500]))
                + ")",
                ids[offset : offset + 500],
            )
        ]

    def stats(self) -> list[dict[str, Any]]:
        """Rows of the stats table; [] for a store built before it existed."""
        try:
            rows = self.connection.execute("SELECT * FROM stats ORDER BY documents DESC")
        except sqlite3.OperationalError:
            return []
        return [dict(row) for row in rows]

    def _cases(self) -> dict[str, list[str]]:
        """Case number ("2019다12345") -> precedent paths, read once from the file names
        (precedent-kr-main/…/대법원_2020-01-09_2019다12345.md); about a second."""
        if getattr(self, "_case_paths", None) is None:
            cases: dict[str, list[str]] = {}
            rows = self.connection.execute(
                "SELECT DISTINCT source_path FROM chunks"
                " WHERE source_path >= 'precedent-kr-main/' AND source_path < 'precedent-kr-main0'"
            )
            for (path,) in rows:
                name = path.rsplit("/", 1)[-1].removesuffix(".md")
                for match in CASE_NUMBER.finditer(name.split("_", 2)[-1]):
                    cases.setdefault(match.group(0), []).append(path)
            self._case_paths = cases
        return self._case_paths

    def precedent_paths(self, case_number: str) -> list[str]:
        return self._cases().get(case_number, [])

    def precedent_documents(self) -> dict[str, str]:
        """Precedent document id -> source path (D-69), read once like _cases: the
        precedent view opens a document by id and the store has no index on it."""
        if getattr(self, "_precedent_documents", None) is None:
            rows = self.connection.execute(
                "SELECT DISTINCT document_id, source_path FROM chunks"
                " WHERE source_path >= 'precedent-kr-main/' AND source_path < 'precedent-kr-main0'"
            )
            self._precedent_documents = {document_id: path for document_id, path in rows}
        return self._precedent_documents

    def precedent_document_for_path(self, source_path: str) -> str | None:
        """Document id of a precedent file, the inverse of precedent_documents."""
        if getattr(self, "_documents_by_path", None) is None:
            self._documents_by_path = {path: document_id for document_id, path in self.precedent_documents().items()}
        return self._documents_by_path.get(source_path)

    def precedent_card(self, source_path: str) -> dict[str, Any] | None:
        """One chunk's document id, title and metadata for a precedent file, without text."""
        row = self.connection.execute(
            "SELECT document_id, document_title, metadata_json FROM chunks WHERE source_path = ? LIMIT 1",
            (source_path,),
        ).fetchone()
        if row is None:
            return None
        return {
            "document_id": row["document_id"],
            "document_title": row["document_title"],
            "metadata": json.loads(row["metadata_json"]),
        }

    def case_codes(self) -> set[str]:
        """Case type codes ("다", "구합") common enough to read in a question."""
        counts: dict[str, int] = {}
        for number in self._cases():
            code = CASE_NUMBER.fullmatch(number).group(2)
            counts[code] = counts.get(code, 0) + 1
        return {code for code, count in counts.items() if count >= MIN_CASE_CODE_COUNT}

    def find_by_source_path(self, source_path: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM chunks WHERE source_path = ? ORDER BY rowid",
            (source_path,),
        )
        return [self._record(row) for row in rows]

    def ordinance_titles(self, region: str) -> list[tuple[str, str]]:
        """(title, source path) of each ordinance in a folder ("대구광역시/동구"), read on the
        source_path index; a few thousand rows at most, kept after the first read."""
        cache = self.__dict__.setdefault("_ordinance_titles", {})
        if region not in cache:
            low = f"ordinance-kr-main/{region}/"
            rows = self.connection.execute(
                "SELECT DISTINCT document_title, source_path FROM chunks WHERE source_path >= ? AND source_path < ?",
                (low, low[:-1] + "0"),
            )
            cache[region] = [(title, path) for title, path in rows]
        return cache[region]


def _record(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "text": row["text"],
        "metadata": json.loads(row["metadata_json"]),
        "is_short": bool(row["is_short"]),
        "duplicate_of": row["duplicate_of"],
    }
