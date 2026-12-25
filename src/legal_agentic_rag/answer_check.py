"""Check the articles an answer names against the sources it was written from.

The answer model is told to use only the sources, but it also knows Korean law
and sometimes names an article it was not given: asked about a deposit, it cited
주택임대차보호법 제3조의2 while the sources held 제3조의3 and 제10조. Such an
article may well exist and even apply, but nothing on screen backs it, and that is
exactly the kind of confident detail a reader cannot check.

Each article mention ("근로기준법 제26조", "「민법」 제750조", "같은 법 제28조")
is resolved to a law with the same rules the knowledge graph uses for citations
inside the corpus, then sorted into:

- source: the article is one of the sources.
- mentioned: a source's text cites it (a precedent's 참조조문, a statute pointing
  to another article). Not shown on its own, but the reader can find it.
- unsupported: neither. These are flagged on screen.

A bare "제3조" with no law named before it is skipped: it usually continues the
previous mention, and there is nothing to check it against otherwise.
"""

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from legal_agentic_rag.graph import KnowledgeGraph, extract_references, normalize_title

OPEN_PAREN = re.compile(r"(?<=\S)([(（])")
# Words that name a kind of law, not a law, when they stand alone.
GENERIC_TITLES = frozenset({"시행령", "시행규칙", "규칙", "법률", "규정", "조례"})


@dataclass(frozen=True)
class ArticleMention:
    law: str
    article: str
    status: str  # "source" | "mentioned" | "unsupported"


@dataclass(frozen=True)
class ArticleCheck:
    mentions: list[ArticleMention] = field(default_factory=list)

    @property
    def unsupported(self) -> list[ArticleMention]:
        return [mention for mention in self.mentions if mention.status == "unsupported"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "checked": len(self.mentions),
            "mentions": [asdict(mention) for mention in self.mentions],
            "unsupported": [asdict(mention) for mention in self.unsupported],
        }


class KnownTitles:
    """Law names the check recognizes: every title in the graph, plus the sources'
    own titles so the check also works without one."""

    def __init__(self, graph: KnowledgeGraph | None, own: set[str]):
        self.graph, self.own = graph, own

    def __contains__(self, title: object) -> bool:
        if not isinstance(title, str):
            return False
        return title in self.own or (self.graph is not None and bool(self.graph.raw_titles(title)))


def _cited(text: str, metadata: dict[str, Any], titles: KnownTitles) -> set[tuple[str, str]]:
    """(law, article) pairs a source's text cites, its own bare mentions included."""
    own = normalize_title(metadata.get("document_title", ""))
    return {
        (reference.title or own, reference.article)
        for reference in extract_references(
            text, metadata.get("document_id", ""), metadata.get("document_title", ""), metadata.get("authority_type", ""), titles
        )
    }


def check_articles(
    answer: str | None, sources: list[dict[str, Any]], graph: KnowledgeGraph | None = None
) -> ArticleCheck:
    if not answer:
        return ArticleCheck()
    own_titles = {normalize_title(s["metadata"].get("document_title", "")) for s in sources}
    titles = KnownTitles(graph, own_titles)
    given = {
        (normalize_title(s["metadata"].get("document_title", "")), s["metadata"].get("article_number", ""))
        for s in sources
    }
    cited = set().union(*(_cited(s.get("text", ""), s["metadata"], titles) for s in sources)) if sources else set()
    mentions: list[ArticleMention] = []
    written = normalize_title(re.sub(r"[「」『』]", "", answer))
    for title, article in named_articles(answer, titles, own_titles):
        key = (title, article)
        status = "source" if key in given else "mentioned" if key in cited else "unsupported"
        if status == "unsupported" and not _written_with(written, title, article):
            # A bare "제3조의3" takes the last law named before it, and an answer on
            # 주택임대차보호법 that quotes "「민사집행법」 제41조에도 불구하고" then reads its
            # own 제3조의3, 제6조 and 제8조 as 민사집행법's: four articles flagged, the
            # answer rewritten (twice the time and cost) and the warning left on screen
            # for an answer that named only its sources (2026-11-10). An article the
            # answer never wrote next to that law belongs to the source that has it.
            backed = sorted(t for t, a in given | cited if a == article)
            if backed:
                key = (backed[0], article)
                title = backed[0]
                status = "source" if key in given else "mentioned"
        law = next(iter(graph.raw_titles(title)), title) if graph is not None else title
        mentions.append(ArticleMention(law=law, article=article, status=status))
    return ArticleCheck(mentions)


def _written_with(written: str, title: str, article: str) -> bool:
    """The answer wrote this article right after this law's name ("민법 제750조",
    "「민법」 제750조"): written is the answer without spaces and quote marks."""
    return bool(re.search(re.escape(f"{title}{article}") + r"(?!의?\d)", written))


def named_articles(text: str, titles: Any, own_titles: set[str] | None = None) -> list[tuple[str, str]]:
    """(normalized law title, article) for each article a text names, in order.

    titles answers `in` for known law names. A law named only by its kind
    ("시행규칙 제24조") is resolved to the one title in own_titles ending that way,
    if there is exactly one, and skipped otherwise."""
    # Answers cite in parentheses glued to the previous word: "아닙니다(근로자퇴직급여 보장법
    # 제4조)". Split them off, or the law name is read as "아닙니다(근로자퇴직급여" + "보장법".
    text = OPEN_PAREN.sub(r" \1", text)
    named: list[tuple[str, str]] = []
    # Read as a precedent reads: a bare article takes the last law named, or is skipped.
    for reference in extract_references(text, "", "", "precedent", titles):
        title = reference.title
        if title in GENERIC_TITLES:
            matches = {own for own in own_titles or set() if own.endswith(title)}
            title = matches.pop() if len(matches) == 1 else None
        if title is not None:
            named.append((title, reference.article))
    return named


# A sentence ends at ".", "!" or "?" before a space, or at a line break.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
# Citation markers at the start of a piece, such as "[4] " or "[3][4]".
LEADING_MARKERS = re.compile(r"(?:\[\d+\]\s*)+")


def attach_markers(sentences: list[str]) -> list[str]:
    """Citation markers joined to the sentence they follow.

    "… 합니다. [4]" splits after the period, so its "[4]" ends up alone or at the
    start of the next sentence. Left there, a dropped sentence leaves a bare "[4]"
    behind, or takes the marker of the sentence before it."""
    joined: list[str] = []
    for sentence in sentences:
        leading = LEADING_MARKERS.match(sentence)
        if leading and joined:
            joined[-1] = f"{joined[-1]} {leading.group(0).strip()}"
            sentence = sentence[leading.end():]
        if sentence.strip():
            joined.append(sentence)
    return joined


def drop_sentences(answer: str, unbacked: Any) -> tuple[str, int, int]:
    """The answer without the sentences unbacked(sentence) flags, and how many were
    dropped of how many. Lines keep their breaks, so lists and headings stay as they
    were; a line left empty goes."""
    kept_lines: list[str] = []
    total = dropped = 0
    for line in answer.split("\n"):
        sentences = attach_markers([s for s in SENTENCE_END.split(line) if s.strip()])
        if not sentences:
            kept_lines.append(line)
            continue
        kept = []
        for sentence in sentences:
            total += 1
            if unbacked(sentence):
                dropped += 1
            else:
                kept.append(sentence)
        if kept:
            kept_lines.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept_lines)).strip(), dropped, total
