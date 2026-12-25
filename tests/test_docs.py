"""The docs say only what is true of the code (docs/decisions.md D-60).

Two kinds of document:
- living docs describe the system as it is now (LIVING below). Every repo path and
  every `module.name` they put in backticks must exist, so moving or renaming code
  without fixing the docs fails here.
- records (update notes, the early evaluation history, the archived spec) are dated
  and never edited to match later code; they may name files that no longer exist.

In every tracked Markdown file, relative links and their #anchors must resolve, and
no link may carry a line number (file.py:120 works in one editor only and goes stale
with the next edit; name the symbol instead).
"""

import ast
import re
import subprocess
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "legal_agentic_rag"
LIVING = [
    "README.md",
    "CLAUDE.md",
    "docs/decisions.md",
    "docs/how-we-work.md",
    "docs/ROADMAP.md",
    "docs/guide/*.md",
    "docs/design/README.md",
    "docs/design/case-handling.md",
    "docs/design/reading-map.md",
    "docs/design/retrieval-and-trust.md",
    "docs/design/trust-formula-vs-paper.md",
    "docs/evaluation/README.md",
    "docs/evaluation/datasets.md",
    "docs/evaluation/klac.md",
    "docs/updates/README.md",
]

LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
CODE_SPAN = re.compile(r"`([^`\n]+)`")
REPO_PATH = re.compile(r"^(?:src|scripts|tests|web|data|docs|config|frontend)/\S+$")
MODULE_NAME = re.compile(r"^([a-z_][a-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)$")
# `article_dates.sqlite3`, `llm.py`: file names, not module attributes.
FILE_SUFFIXES = {"py", "md", "json", "jsonl", "csv", "txt", "sqlite3", "ts", "tsx", "yaml", "toml", "pdf", "svg", "png"}


def _git(*args: str) -> list[str]:
    try:
        output = subprocess.run(
            ["git", "-C", str(ROOT), "-c", "core.quotepath=off", *args],
            capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not available")
    return [line for line in output.splitlines() if line]


@lru_cache(maxsize=1)
def tracked_docs() -> tuple[str, ...]:
    """Tracked Markdown files still on disk (one deleted but not yet committed is skipped)."""
    return tuple(doc for doc in _git("ls-files", "*.md") if (ROOT / doc).is_file())


def living_docs() -> list[str]:
    found = {str(path.relative_to(ROOT).as_posix()) for pattern in LIVING for path in ROOT.glob(pattern)}
    return sorted(found)


def _outside_code_blocks(text: str):
    in_code = False
    for number, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if not in_code:
            yield number, line


def slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading.replace("`", "")).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


@lru_cache(maxsize=None)
def anchors(path: Path) -> frozenset[str]:
    seen: dict[str, int] = {}
    result = set()
    for _, line in _outside_code_blocks(path.read_text(encoding="utf-8")):
        match = HEADING.match(line)
        if match:
            base = slug(match.group(1))
            count = seen.get(base, 0)
            result.add(base if count == 0 else f"{base}-{count}")
            seen[base] = count + 1
    return frozenset(result)


@lru_cache(maxsize=None)
def module_names(module: str) -> frozenset[str] | None:
    """Top-level names of src/legal_agentic_rag/<module>.py (or eval/<module>.py)."""
    for path in (PACKAGE / f"{module}.py", PACKAGE / "eval" / f"{module}.py"):
        if path.is_file():
            names = set()
            for node in ast.parse(path.read_text(encoding="utf-8")).body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.add(node.name)
                elif isinstance(node, ast.Assign):
                    names |= {target.id for target in node.targets if isinstance(target, ast.Name)}
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                    names.add(node.target.id)
            return frozenset(names)
    return None


@lru_cache(maxsize=1)
def ignored(paths: tuple[str, ...]) -> frozenset[str]:
    """The paths .gitignore covers: generated data a fresh clone does not have yet."""
    if not paths:
        return frozenset()
    # Bytes, not text: on Windows text mode writes "\n" as "\r\n", git then looks up
    # "path\r", and every ignored path that is missing reads as a broken reference.
    result = subprocess.run(
        ["git", "-C", str(ROOT), "-c", "core.quotepath=off", "check-ignore", "--no-index", "--stdin"],
        input="\n".join(paths).encode("utf-8"), capture_output=True,
    )
    return frozenset(result.stdout.decode("utf-8").splitlines())


def link_problems(doc: str) -> list[str]:
    path = ROOT / doc
    problems = []
    for number, line in _outside_code_blocks(path.read_text(encoding="utf-8")):
        for target in LINK.findall(line):
            if re.match(r"^[a-z]+:", target):
                continue
            file_part, _, anchor = target.partition("#")
            if re.search(r":\d+$", file_part):
                problems.append(f"{doc}:{number}: line-number link {target} (name the symbol instead)")
                continue
            destination = (path.parent / unquote(file_part)).resolve() if file_part else path
            if not destination.exists():
                problems.append(f"{doc}:{number}: missing file {target}")
            elif anchor and destination.suffix == ".md" and unquote(anchor) not in anchors(destination):
                problems.append(f"{doc}:{number}: missing anchor {target}")
    return problems


def code_problems(doc: str) -> list[str]:
    candidates: list[tuple[int, str]] = []
    problems = []
    for number, line in _outside_code_blocks((ROOT / doc).read_text(encoding="utf-8")):
        for span in CODE_SPAN.findall(line):
            span = span.strip().rstrip(".,:;)")
            if REPO_PATH.match(span):
                if not re.search(r"[<>{}*…]", span):
                    candidates.append((number, span))
                continue
            match = MODULE_NAME.match(span)
            if match and match.group(2) not in FILE_SUFFIXES:
                names = module_names(match.group(1))
                if names is not None and match.group(2) not in names:
                    problems.append(f"{doc}:{number}: `{span}` is not a top-level name of {match.group(1)}.py")
    skip = ignored(tuple(sorted({span for _, span in candidates})))
    for number, span in candidates:
        if span not in skip and not (ROOT / span).exists():
            problems.append(f"{doc}:{number}: `{span}` does not exist")
    return problems


def test_links_and_anchors_resolve_in_every_tracked_doc():
    problems = [problem for doc in tracked_docs() for problem in link_problems(doc)]
    assert not problems, "\n".join(problems)


def test_living_docs_name_only_code_that_exists():
    problems = [problem for doc in living_docs() for problem in code_problems(doc)]
    assert not problems, "\n".join(problems)


def test_docs_hold_no_control_characters():
    """A Windows path typed into a Python string ("scripts\\build_…") once left a backspace in a doc."""
    problems = [
        f"{doc}:{number}"
        for doc in tracked_docs()
        for number, line in enumerate((ROOT / doc).read_text(encoding="utf-8").splitlines(), start=1)
        if any(ord(char) < 32 and char != "\t" for char in line)
    ]
    assert not problems, "control characters in: " + ", ".join(problems)


def test_the_checks_catch_drift():
    """A renamed function, a deleted file and a stale line link are each reported."""
    doc = ROOT / "docs" / "_drift_check.md"
    doc.write_text(
        "`trust.no_such_function` `scripts/no_such_script.py` `trust.WEIGHTS` `llm.py`\n"
        "[a](../src/legal_agentic_rag/trust.py:10) [b](decisions.md#no-such-heading) [c](decisions.md#결정-기록)\n",
        encoding="utf-8",
    )
    try:
        code = code_problems("docs/_drift_check.md")
        links = link_problems("docs/_drift_check.md")
    finally:
        doc.unlink()
    assert [p.split(": ", 1)[1] for p in code] == [
        "`trust.no_such_function` is not a top-level name of trust.py",
        "`scripts/no_such_script.py` does not exist",
    ]
    assert [p.split(": ", 1)[1].split(" ")[0] for p in links] == ["line-number", "missing"]
