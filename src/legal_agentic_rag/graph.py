"""Article reference graph stored in SQLite.

Edges link a chunk to the chunks of the articles its text cites. Only edges
whose target is a real chunk are stored, so the API can answer graph queries
from disk without loading the graph into memory.
"""

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

# "제6조의3" is a branch article, but in "제50조의 1주" the 의 is a particle: a number
# with a unit of quantity right after it is not a branch number. Only right after it,
# so "제3조의2 일부" and "제3조의2 세입자" stay branch articles.
ARTICLE_REFERENCE = re.compile(
    r"제\s*(\d+)\s*조"
    r"(?:\s*의\s*(\d+)(?!\d|주|일|개월|년|시간|분|회|명|퍼센트|%|세|원|배|층|차))?"
)
HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s+")
QUOTED_LAW_AT_END = re.compile(r"[「『]([^」』]+)[」』]\s*$")
TRAILING_PARENTHETICAL = re.compile(r"\([^()]*\)\s*$")
SAME_LAW_AT_END = re.compile(
    r"(?:^|[^가-힣])(?:같은|동)\s*(법률|법|영|규칙|조례|규정|시행령|시행규칙)"
    r"\s*(시행령|시행규칙)?\s*$"
)
# Common short names whose stored title differs.
TITLE_ALIASES = {"헌법": "대한민국헌법"}
THIS_DOCUMENT_AT_END = re.compile(r"(?:^|[^가-힣])이\s*(?:법률|법|영|규칙|조례|규정)\s*$")
BARE_PARENT_AT_END = re.compile(r"(?:^|[^가-힣])(법|영)\s*$")
LAW_LIKE_WORD = re.compile(r"[가-힣A-Za-z0-9ㆍ]+(?:법률|법|령|규칙|조례|규정)$")
# Text allowed between two article mentions that share one law, e.g.
# "민법 제750조, 제751조" or "같은 법 제3조 제1항 및 제5조".
CONTINUATION_GAP = re.compile(
    r"^(?:\s|,|ㆍ|·|및|또는|내지|부터|까지|와|과|~|제\s*\d+\s*(?:항|호|목)|\d+)*$"
)
SENTENCE_BREAK = re.compile(r"[.。\n\[\]【】/:;]")
DOT_VARIANTS = str.maketrans({"·": "ㆍ", "∙": "ㆍ", "・": "ㆍ", "‧": "ㆍ"})
MAX_NAME_WORDS = 8
NAME_WINDOW = 80
# A title shared by more documents than this is too ambiguous to link.
MAX_DOCUMENTS_PER_TITLE = 4

SCHEMA = (
    "CREATE TABLE edges (source BLOB NOT NULL, target BLOB NOT NULL,"
    " PRIMARY KEY (source, target)) WITHOUT ROWID",
    "CREATE TABLE reference_counts (source BLOB PRIMARY KEY,"
    " total INTEGER NOT NULL, resolved INTEGER NOT NULL) WITHOUT ROWID",
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    # Normalized law title -> the stored titles it covers, for finding law names in questions.
    "CREATE TABLE titles (title TEXT PRIMARY KEY, raw_titles TEXT NOT NULL,"
    " documents INTEGER NOT NULL) WITHOUT ROWID",
)


def normalize_title(title: str) -> str:
    return re.sub(r"\s+", "", title.translate(DOT_VARIANTS))


def _base_title(title: str) -> str:
    return re.sub(r"(시행령|시행규칙)$", "", title)


@dataclass(frozen=True)
class Reference:
    article: str
    # Exactly one of these is set: the citing document itself, or a law title.
    document_id: str | None = None
    title: str | None = None


def extract_references(
    text: str,
    document_id: str,
    document_title: str,
    authority_type: str,
    known_titles: set[str],
) -> list[Reference]:
    """Find article citations in a chunk and decide which law each one cites.

    A mention takes its law from the words right before it (a quoted or known
    law name, "같은 법", "이 법", or "법"/"영" inside a decree); failing that,
    from the previous mention when only separators lie between them; failing
    that, it cites its own document. Precedents have no articles of their own,
    so a bare mention there uses the last named law or is dropped.
    """
    lines = text.splitlines()
    body = "\n".join(lines[1:]) if lines and HEADING_LINE.match(lines[0]) else text
    own_title = normalize_title(document_title)
    references: list[Reference] = []
    seen: set[Reference] = set()
    last_law: str | None = None
    previous_end = 0
    previous: Reference | None = None
    for match in ARTICLE_REFERENCE.finditer(body):
        article = f"제{match.group(1)}조" + (f"의{match.group(2)}" if match.group(2) else "")
        window = body[max(0, match.start() - NAME_WINDOW) : match.start()]
        law = _law_before(window, own_title, last_law, known_titles)
        if law == "":
            reference = Reference(article, document_id=document_id)
        elif law is not None:
            last_law = law
            reference = (
                Reference(article, document_id=document_id)
                if law == own_title
                else Reference(article, title=law)
            )
        elif previous is not None and CONTINUATION_GAP.match(
            body[previous_end : match.start()]
        ):
            reference = Reference(article, previous.document_id, previous.title)
        elif authority_type == "precedent":
            reference = Reference(article, title=last_law) if last_law else None
        else:
            reference = Reference(article, document_id=document_id)
        previous_end = match.end()
        previous = reference
        if reference is not None and reference not in seen:
            seen.add(reference)
            references.append(reference)
    return references


def _law_before(
    window: str, own_title: str, last_law: str | None, known_titles: set[str]
) -> str | None:
    """Return the law named right before a mention: a normalized title, ""
    for the citing document itself, or None when no law is named."""
    window = window.rstrip()
    while TRAILING_PARENTHETICAL.search(window):
        window = TRAILING_PARENTHETICAL.sub("", window).rstrip()
    quoted = QUOTED_LAW_AT_END.search(window)
    if quoted:
        return normalize_title(quoted.group(1))
    same = SAME_LAW_AT_END.search(window)
    if same:
        if last_law is None:
            return None
        kind, suffix = same.group(1), same.group(2)
        if kind in {"시행령", "시행규칙"}:
            suffix = kind
        if suffix:
            return _base_title(last_law) + suffix
        if kind == "영":
            return _base_title(last_law) + "시행령"
        return last_law
    if THIS_DOCUMENT_AT_END.search(window):
        return ""
    words = SENTENCE_BREAK.split(window)[-1].split()[-MAX_NAME_WORDS:]
    for size in range(len(words), 0, -1):
        candidate = re.sub(r"^[^가-힣A-Za-z0-9]+", "", normalize_title("".join(words[-size:])))
        candidate = TITLE_ALIASES.get(candidate, candidate)
        if candidate.startswith("구") and candidate[1:] in known_titles:
            return candidate[1:]
        if candidate in known_titles:
            return candidate
    parent = BARE_PARENT_AT_END.search(window)
    if parent and own_title.endswith(("시행령", "시행규칙")):
        return _base_title(own_title) + ("시행령" if parent.group(1) == "영" else "")
    if words:
        last_word = re.sub(r"^[^가-힣A-Za-z0-9]+", "", normalize_title(words[-1]))
        if LAW_LIKE_WORD.fullmatch(last_word) and last_word not in {"법", "영"}:
            # A law we do not have; recorded so it counts as unresolved.
            return last_word
    return None


def build_graph_store(
    chunk_store_path: Path, output_path: Path, log_every: int = 200_000
) -> dict[str, int]:
    """Build the reference graph from the SQLite chunk store into output_path."""
    import logging

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary_path.unlink(missing_ok=True)
    connection = sqlite3.connect(temporary_path)
    connection.execute("PRAGMA journal_mode = OFF")
    connection.execute("PRAGMA synchronous = OFF")
    connection.execute("ATTACH DATABASE ? AS store", (str(chunk_store_path),))
    for statement in SCHEMA:
        connection.execute(statement)
    connection.create_function("normalize_title", 1, normalize_title, deterministic=True)

    connection.executescript(
        """
        CREATE TEMP TABLE articles AS
            SELECT id AS chunk_id, document_id, normalize_title(document_title) AS title,
                   document_title AS raw_title, article_number AS article
            FROM store.chunks WHERE article_number != '';
        CREATE INDEX temp.articles_document ON articles (document_id, article);
        CREATE INDEX temp.articles_title ON articles (title, article);
        CREATE TEMP TABLE title_documents AS
            SELECT title, count(DISTINCT document_id) AS documents
            FROM articles GROUP BY title;
        CREATE UNIQUE INDEX temp.title_documents_title ON title_documents (title);
        CREATE TEMP TABLE refs (
            ref_id INTEGER PRIMARY KEY, source TEXT NOT NULL,
            document_id TEXT, title TEXT, article TEXT NOT NULL,
            resolved INTEGER NOT NULL DEFAULT 0
        );
        """
    )
    known_titles = {row[0] for row in connection.execute("SELECT title FROM title_documents")}

    reader = sqlite3.connect(f"file:{chunk_store_path.as_posix()}?mode=ro", uri=True)
    rows = reader.execute(
        "SELECT id, document_id, document_title, authority_type, text FROM chunks"
    )
    batch: list[tuple[Any, ...]] = []
    chunk_count = 0
    reference_rows = 0
    for chunk_id, document_id, document_title, authority_type, text in rows:
        chunk_count += 1
        for reference in extract_references(
            text, document_id, document_title, authority_type, known_titles
        ):
            batch.append((chunk_id, reference.document_id, reference.title, reference.article))
        if len(batch) >= 50_000:
            reference_rows += _insert_refs(connection, batch)
            batch.clear()
        if log_every and chunk_count % log_every == 0:
            logging.info("Scanned %s chunks, %s references", chunk_count, reference_rows + len(batch))
    reference_rows += _insert_refs(connection, batch)
    reader.close()
    logging.info("Scanned %s chunks, %s references; resolving", chunk_count, reference_rows)

    connection.executescript(
        f"""
        CREATE TEMP TABLE matches AS
            SELECT r.ref_id, r.source, a.chunk_id AS target
            FROM refs r JOIN articles a
              ON r.document_id IS NOT NULL AND a.document_id = r.document_id
             AND a.article = r.article
            UNION ALL
            SELECT r.ref_id, r.source, a.chunk_id
            FROM refs r
            JOIN title_documents t ON r.title IS NOT NULL AND t.title = r.title
             AND t.documents <= {MAX_DOCUMENTS_PER_TITLE}
            JOIN articles a ON a.title = r.title AND a.article = r.article;
        DELETE FROM matches WHERE source = target;
        UPDATE refs SET resolved = 1 WHERE ref_id IN (SELECT ref_id FROM matches);
        INSERT OR IGNORE INTO edges
            SELECT unhex(source), unhex(target) FROM matches ORDER BY 1, 2;
        INSERT INTO reference_counts
            SELECT unhex(source), count(*), sum(resolved) FROM refs GROUP BY source;
        CREATE INDEX edges_target ON edges (target);
        INSERT INTO titles
            SELECT title, json_group_array(DISTINCT raw_title), count(DISTINCT document_id)
            FROM articles GROUP BY title;
        """
    )
    stats = {
        "chunks": chunk_count,
        "references": reference_rows,
        "resolved_references": connection.execute("SELECT count(*) FROM refs WHERE resolved").fetchone()[0],
        "edges": connection.execute("SELECT count(*) FROM edges").fetchone()[0],
        "sources_with_references": connection.execute("SELECT count(*) FROM reference_counts").fetchone()[0],
    }
    top_unresolved = connection.execute(
        "SELECT coalesce(title, '(같은 문서)'), count(*) FROM refs WHERE NOT resolved"
        " GROUP BY 1 ORDER BY 2 DESC LIMIT 20"
    ).fetchall()
    connection.executemany(
        "INSERT INTO meta VALUES (?, ?)",
        [(key, str(value)) for key, value in stats.items()]
        + [("top_unresolved", repr(top_unresolved))],
    )
    connection.commit()
    connection.execute("DETACH DATABASE store")
    connection.close()
    temporary_path.replace(output_path)
    logging.info("Top unresolved targets: %s", top_unresolved)
    return stats


def _insert_refs(connection: sqlite3.Connection, rows: list[tuple[Any, ...]]) -> int:
    connection.executemany(
        "INSERT INTO refs (source, document_id, title, article) VALUES (?, ?, ?, ?)", rows
    )
    return len(rows)


def _key(chunk_id: str) -> bytes:
    try:
        return bytes.fromhex(chunk_id)
    except ValueError:
        return chunk_id.encode("utf-8")


class KnowledgeGraph:
    """Read-only view of the graph store; queries go to disk, not memory."""

    def __init__(self, connection: sqlite3.Connection | None = None):
        self.connection = connection

    @classmethod
    def load(cls, path: Path) -> "KnowledgeGraph":
        if not path.is_file():
            raise FileNotFoundError(f"Knowledge graph not found: {path}")
        return cls(
            sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, check_same_thread=False)
        )

    @classmethod
    def empty(cls) -> "KnowledgeGraph":
        return cls()

    def _targets(self, keys: list[bytes]) -> set[bytes]:
        if self.connection is None or not keys:
            return set()
        return {
            row[0]
            for offset in range(0, len(keys), 500)
            for row in self.connection.execute(
                "SELECT target FROM edges WHERE source IN ("
                + ",".join("?" * len(keys[offset : offset + 500]))
                + ")",
                keys[offset : offset + 500],
            )
        }

    def expand(self, seed_ids: list[str], depth: int = 1) -> list[str]:
        seeds = {_key(seed) for seed in seed_ids}
        visited = set(seeds)
        frontier = list(seeds)
        related: set[bytes] = set()
        for _ in range(depth):
            found = self._targets(frontier) - visited
            related.update(found)
            visited.update(found)
            frontier = list(found)
        return sorted(key.hex() for key in related)

    def cited_by(self, chunk_id: str, limit: int | None = None) -> list[str]:
        """Chunks whose text cites this chunk's article (reverse edges)."""
        if self.connection is None:
            return []
        rows = self.connection.execute(
            "SELECT source FROM edges WHERE target = ?" + (" LIMIT ?" if limit else ""),
            (_key(chunk_id), limit) if limit else (_key(chunk_id),),
        )
        return [row[0].hex() for row in rows]

    def cited_by_count(self, chunk_id: str) -> int:
        if self.connection is None:
            return 0
        return self.connection.execute(
            "SELECT count(*) FROM edges WHERE target = ?", (_key(chunk_id),)
        ).fetchone()[0]

    def raw_titles(self, title: str) -> list[str]:
        """Stored document titles for a normalized law title ([] when unknown)."""
        if self.connection is None:
            return []
        row = self.connection.execute(
            "SELECT raw_titles FROM titles WHERE title = ?", (title,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def question_articles(self, question: str) -> tuple[list[tuple[str, str]], list[str]]:
        """Articles a question names, as (normalized title, article), and law names
        in it that the data does not have."""
        known = _KnownTitles(self)
        found: list[tuple[str, str]] = []
        unknown: list[str] = []
        for reference in extract_references(question, "", "", "question", known):
            if reference.title is None:
                continue
            if reference.title in known:
                found.append((reference.title, reference.article))
            elif reference.title not in unknown:
                unknown.append(reference.title)
        return found, unknown


class _KnownTitles:
    """Set-like view over the titles table, so extract_references can test names lazily."""

    def __init__(self, graph: KnowledgeGraph):
        self.graph = graph

    def __contains__(self, title: object) -> bool:
        return isinstance(title, str) and bool(self.graph.raw_titles(title))
