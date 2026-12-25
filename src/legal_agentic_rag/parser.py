import hashlib
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterator

import yaml

logger = logging.getLogger(__name__)

ARTICLE_HEADING = re.compile(
    r"^\s{0,3}#{1,6}\s*(제\s*\d+\s*조(?:\s*의\s*\d+)?)(?:\s*[\[(（(].*)?$"
)
MARKDOWN_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
# 편·장·절·관 headings, without trailing amendment notes such as "<개정 1990.1.13>".
DIVISION_HEADING = re.compile(r"^제\s*\d+\s*(?:편|장|절|관)(?:의\s*\d+)?(?:\s+[^<]*)?")
DATE_KEYS = ("시행일자", "시행일", "시행일자시작", "effective_date")
TITLE_KEYS = ("제목", "법령명", "자치법규명", "행정규칙명", "사건명", "title")
MAX_CHUNK_CHARS = 6000


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    metadata: dict[str, str | int | float | bool]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _frontmatter(content: str, path: Path) -> tuple[dict[str, Any], str]:
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, content
    closing = next(
        (index for index in range(1, len(lines)) if lines[index].strip() == "---"),
        None,
    )
    if closing is None:
        raise ValueError(f"Unterminated YAML front matter: {path}")
    try:
        metadata = yaml.safe_load("\n".join(lines[1:closing])) or {}
    except yaml.YAMLError as error:
        raise ValueError(f"Invalid YAML front matter in {path}: {error}") from error
    if not isinstance(metadata, dict):
        raise ValueError(f"YAML front matter must be a mapping: {path}")
    return metadata, "\n".join(lines[closing + 1 :])


def _metadata_value(value: Any) -> str | int | float | bool:
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _collection_for(path: Path, raw_root: Path) -> str:
    try:
        return path.relative_to(raw_root).parts[0]
    except (ValueError, IndexError):
        return path.parent.name


def _authority_type(collection: str) -> str:
    name = collection.lower()
    if "precedent" in name:
        return "precedent"
    if "ordinance" in name:
        return "ordinance"
    if "admrule" in name or "administrative" in name:
        return "administrative_rule"
    return "statute"


def _document_title(metadata: dict[str, Any], path: Path) -> str:
    for key in TITLE_KEYS:
        value = metadata.get(key)
        if value:
            return str(value)
    return path.stem


def _effective_date(metadata: dict[str, Any]) -> str:
    for key in DATE_KEYS:
        value = metadata.get(key)
        if value:
            return str(value)
    return ""


def _split_text(text: str) -> list[str]:
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + MAX_CHUNK_CHARS, len(text))
        if end < len(text):
            boundary = max(
                text.rfind("\n", start + MAX_CHUNK_CHARS // 2, end),
                text.rfind(" ", start + MAX_CHUNK_CHARS // 2, end),
            )
            if boundary > start:
                end = boundary + 1
        part = text[start:end].strip()
        if part:
            chunks.append(part)
        start = end
    return chunks


def _split_sections(body: str) -> list[tuple[str, str, str, str]]:
    """Split a document into (heading, article number, text, section path) sections.

    The section path names the 편/장/절/관 the section sits in, e.g.
    "제3편 채권 › 제5장 불법행위". It is display metadata only: it does not
    change how sections are split, so chunk ids stay the same.
    """
    sections: list[tuple[str, str, str, str]] = []
    current_heading = ""
    current_article = ""
    current_path = ""
    current_lines: list[str] = []
    divisions: dict[int, str] = {}

    def flush() -> None:
        text = "\n".join(current_lines).strip()
        if text:
            sections.append((current_heading, current_article, text, current_path))

    for line in body.splitlines():
        heading = MARKDOWN_HEADING.match(line)
        article = ARTICLE_HEADING.match(line)
        division = DIVISION_HEADING.match(heading.group(2)) if heading else None
        if division:
            level = len(heading.group(1))
            divisions = {depth: name for depth, name in divisions.items() if depth < level}
            divisions[level] = re.sub(r"\s+", " ", division.group(0)).strip()
        section_path = " › ".join(divisions[depth] for depth in sorted(divisions))
        if (
            heading
            and len(heading.group(1)) == 1
            and not sections
            and not current_heading
            and not current_lines
        ):
            continue
        if heading and len(heading.group(1)) >= 2:
            flush()
            current_heading = line.strip()
            current_article = article.group(1) if article else ""
            current_path = section_path
            current_lines = [line]
        else:
            current_lines.append(line)
    flush()
    if not sections and body.strip():
        sections.append(("", "", body.strip(), ""))
    return sections


def parse_markdown_file(path: Path, raw_root: Path) -> list[Chunk]:
    content = path.read_text(encoding="utf-8", errors="replace")
    source_metadata, body = _frontmatter(content, path)
    collection = _collection_for(path, raw_root)
    title = _document_title(source_metadata, path)
    relative_path = path.relative_to(raw_root).as_posix()
    document_id = hashlib.sha256(
        f"{collection}:{relative_path}".encode("utf-8")
    ).hexdigest()
    common: dict[str, str | int | float | bool] = {
        "document_id": document_id,
        "document_title": title,
        "collection": collection,
        "authority_type": _authority_type(collection),
        "source_path": relative_path,
    }
    effective_date = _effective_date(source_metadata)
    if effective_date:
        common["effective_date"] = effective_date
    for key in ("법령구분", "법령종류", "자치법규종류", "행정규칙종류", "사건번호"):
        if source_metadata.get(key):
            common[key] = _metadata_value(source_metadata[key])
    for key in ("출처", "본문출처", "source_url"):
        value = source_metadata.get(key)
        if value and str(value).startswith(("http://", "https://")):
            common["source_url"] = str(value)

    chunks: list[Chunk] = []
    seen_sections: dict[str, int] = {}
    for heading, article_number, text, section_path in _split_sections(body):
        section_key = article_number or heading or "document"
        occurrence = seen_sections.get(section_key, 0)
        seen_sections[section_key] = occurrence + 1
        stable_key = article_number or f"{section_key}:{occurrence}"
        parts = _split_text(text)
        for part_number, part in enumerate(parts, start=1):
            part_key = (
                stable_key
                if part_number == 1
                else f"{stable_key}:part:{part_number}"
            )
            chunk_id = hashlib.sha256(
                f"{document_id}:{part_key}".encode("utf-8")
            ).hexdigest()
            chunk_metadata = dict(common)
            chunk_metadata["chunk_id"] = chunk_id
            if heading:
                chunk_metadata["section_heading"] = heading.lstrip("#").strip()
            if section_path:
                chunk_metadata["section_path"] = section_path
            if article_number:
                chunk_metadata["article_number"] = re.sub(r"\s+", "", article_number)
            chunks.append(Chunk(id=chunk_id, text=part, metadata=chunk_metadata))
    return chunks


def iter_markdown_files(raw_root: Path) -> Iterator[Path]:
    seen_paths: set[Path] = set()
    for path in raw_root.rglob("*.md"):
        if path.name.lower() != "readme.md":
            resolved_path = path.resolve()
            if resolved_path not in seen_paths:
                seen_paths.add(resolved_path)
                yield path


def iter_chunks(
    raw_root: Path, max_files: int | None = None
) -> Iterator[Chunk]:
    if not raw_root.is_dir():
        raise FileNotFoundError(f"Markdown corpus directory not found: {raw_root}")
    for file_number, path in enumerate(iter_markdown_files(raw_root), start=1):
        try:
            yield from parse_markdown_file(path, raw_root)
        except (OSError, ValueError) as error:
            logger.warning("Skipping %s: %s", path, error)
        if max_files is not None and file_number >= max_files:
            break
