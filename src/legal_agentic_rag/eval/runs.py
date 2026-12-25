"""What the evaluation and data scripts in scripts/ share: reading JSONL, the sha256 keys
and JSON files of their model-call caches, and the timestamped report file.

Cache keys and cache files must not change shape: a key made differently, or a file
written elsewhere, would miss every answer already paid for, and the next run would buy
them again. cache_key is the formula every cache used before it moved here (the parts
joined by "|", sha256, hex), and JsonCache writes the same JSON text.
"""

import hashlib
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


def iter_jsonl(path: Path | str) -> Iterator[Any]:
    """The rows of a JSONL file one at a time (for files too big to hold, like the
    chunks). Blank lines are skipped; a line that is not JSON raises ValueError naming
    the file and line."""
    path = Path(path)
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSONL at {path}:{line_number}") from error


def read_jsonl(path: Path | str) -> list[Any]:
    """Every row of a JSONL file (see iter_jsonl)."""
    return list(iter_jsonl(path))


def cache_key(*parts: str) -> str:
    """The key of one cached model call: sha256 of the parts joined by "|", as hex."""
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


class JsonCache:
    """A JSON object kept in one file: read once when made, changed in memory, written
    back whole (UTF-8, Korean as is). Safe to share between threads.

    save_every=N writes the file after every N values put (1: after each one, so a run
    stopped midway keeps them); None writes it only when save() is called. indent is
    the file's indent (None: one line), kept as each cache file has always had it."""

    def __init__(self, path: Path | str, *, indent: int | None = None, save_every: int | None = None):
        self.path, self.indent, self.save_every = Path(path), indent, save_every
        self.lock = threading.Lock()
        self.data: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
        self.added = 0

    def __contains__(self, key: str) -> bool:
        with self.lock:
            return key in self.data

    def __getitem__(self, key: str) -> Any:
        with self.lock:
            return self.data[key]

    def __len__(self) -> int:
        with self.lock:
            return len(self.data)

    def get(self, key: str, default: Any = None) -> Any:
        with self.lock:
            return self.data.get(key, default)

    def put(self, key: str, value: Any) -> None:
        with self.lock:
            self.data[key] = value
            self.added += 1
            if self.save_every and self.added % self.save_every == 0:
                self._write()

    def save(self) -> None:
        with self.lock:
            self._write()

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=self.indent), encoding="utf-8")


def report_path(output_dir: Path | str, prefix: str) -> Path:
    """<output_dir>/<prefix>_<YYYYmmdd_HHMMSS>.json, the time being now; the directory
    is made if it is missing."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{prefix}_{datetime.now():%Y%m%d_%H%M%S}.json"


def write_report(report: Any, path: Path | str, *, indent: int = 1, show: Any = None) -> Path:
    """Write a report as JSON (Korean as is) and, when given, print `show` (usually its
    summary) the same way. Returns the path."""
    path = Path(path)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=indent), encoding="utf-8")
    if show is not None:
        print(json.dumps(show, ensure_ascii=False, indent=indent))
    return path
