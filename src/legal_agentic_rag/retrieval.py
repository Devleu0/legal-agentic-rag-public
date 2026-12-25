"""One retrieval pass: articles the question names, vector search per source type
(for the question and, when available, its legal rewording), articles the rewording
names, the closest articles of the laws it names (law-scoped search), and one graph hop."""

from dataclasses import dataclass, field
from typing import Any, Callable

from legal_agentic_rag.graph import KnowledgeGraph, normalize_title
import re

from legal_agentic_rag.regions import asks_local, subject_match

# Chunks kept per named article: an article split into parts, or the same title
# in a few documents (e.g. old and current versions).
MAX_CHUNKS_PER_ARTICLE = 2
# Pointed-at articles (named, guessed, law-scoped) read before the search hits
# (Retrieval.for_reading): leaves the reader at least four places for the hits.
MAX_POINTED_READ = 6

# Ordinances and administrative rules are most of the corpus, so one mixed search
# lets a similar-sounding agency rule push the statute that answers an everyday
# question out of the top results. Each group is searched on its own instead:
# top_k statutes, and 60% / 40% as many precedents and administrative rules (5 / 3 / 2).
# Ordinances are searched only for questions about one local government
# (legal_agentic_rag.regions), with a precedent-sized quota of their own, and only
# that government's when the place resolves (regions.region_keys).
Groups = tuple[tuple[tuple[str, ...], float], ...]
SEARCH_GROUPS: Groups = (
    (("statute",), 1.0),
    (("precedent",), 0.6),
    (("administrative_rule",), 0.4),
)
LOCAL_SEARCH_GROUPS: Groups = (
    (("statute",), 1.0),
    (("precedent",), 0.6),
    (("ordinance",), 0.6),
    (("administrative_rule",), 0.4),
)
# Kept to one government's ordinances, they are few and all about that place, so they get
# a statute-sized quota: with three, 19 of 37 ordinance questions lost the right article
# before the reader saw it (2026-10-31, data/eval/reports/trust_rewrite_verify_20261031_015141.json).
REGION_SEARCH_GROUPS: Groups = (
    (("statute",), 1.0),
    (("precedent",), 0.6),
    (("ordinance",), 1.0),
    (("administrative_rule",), 0.4),
)

# (top_k, source types[, regions]): regions is passed only to a group of ordinances
# when the question's place resolved, so a search that takes two arguments still works.
Search = Callable[..., list[dict[str, Any]]]
# Precedent chunks kept per case number the question names: the summary parts come first.
MAX_CHUNKS_PER_CASE = 3
# Precedents (distinct cases) closest to the rewording kept besides the capped hits
# (Retrieval.reworded_results), from a precedent-only search REWORDED_SEARCH_DEPTH chunks
# deep. With 3, taken from the rewording's ordinary 3-chunk precedent quota, the precedent
# KLAC's answer rests on reached the answer for 37 of 84 questions, and those scored 3.54
# against 2.66 without it; 8 distinct cases reach 44 (2026-11-12, 158 unseen questions,
# docs/updates/klac-model-comparison-2026-11-12.md). Only the first REWORDED_READ_EARLY are
# read before the search hits, so the reader (verify.MAX_SOURCES) still sees statutes.
REWORDED_PRECEDENTS = 8
REWORDED_SEARCH_DEPTH = 40
REWORDED_READ_EARLY = 3
# Precedents (distinct cases) from the ordinary search hits given to the answer besides
# the confirmed sources (Retrieval.answer_precedents). They come after the statutes on
# screen, past both the reader's places and the answer's few extra sources: for 8 of 91
# KLAC questions the precedent KLAC rests on was found this way and then reached neither
# (KLAC-075: its 판시사항 was the answer, which said "단정할 수 없다") (2026-11-13).
SEARCH_PRECEDENTS = 3
# Words of a question about a court ruling. Not 사건 or 법원 alone: "교통사고 사건",
# "법원에 내려면" ask about the person's own matter.
PRECEDENT_WORDS = re.compile(r"판례|판결|선고|대법원|사건번호|[가-힣]*법원\s?\d")
# Cosine distance from the question as asked to the given chunk ids.
Distances = Callable[[list[str]], dict[str, float]]


@dataclass
class Retrieval:
    vector_results: list[dict[str, Any]]
    graph_results: list[dict[str, Any]] = field(default_factory=list)
    # Chunks of articles the question names outright, e.g. "민법 제750조".
    article_results: list[dict[str, Any]] = field(default_factory=list)
    # Law names in the question that are not in the data, e.g. a fictional act.
    unknown_laws: list[str] = field(default_factory=list)
    # Articles the question's rewording named ("근로기준법 제26조" for a question about
    # notice of dismissal) that exist in the data. Unlike article_results they are a
    # model's guess, so trust scores them by distance like any search hit.
    guessed_results: list[dict[str, Any]] = field(default_factory=list)
    # The closest articles, to the rewording, of the laws the rewording named
    # (find_scoped_articles). The model names the law far more often than the article:
    # with these, the right article was among the candidates for 54 of 71 everyday
    # questions instead of 41 (2026-11-04 analysis, 2.2). Ranked and trusted like guesses.
    scoped_results: list[dict[str, Any]] = field(default_factory=list)
    # Articles a web search named (orchestrator web fallback) that exist in the data.
    # Like guessed_results they are a pointer, not evidence: the chunk text is ours.
    web_results: list[dict[str, Any]] = field(default_factory=list)
    # Ordinances of the place asked about whose titles name the question's subject
    # (find_titled_ordinances): found by title, ranked by distance like any hit.
    title_results: list[dict[str, Any]] = field(default_factory=list)
    # Ordinance folders the search kept to ("대구광역시/동구"); [] when it searched all.
    regions: list[str] = field(default_factory=list)
    # The precedents closest to the rewording (REWORDED_PRECEDENTS), kept although the
    # question as asked is far from them: a KLAC question is a long 甲·乙 story, its
    # precedent's 판시사항 is close to the rewording only, and cap_per_group (by distance
    # to the question) dropped it (7 of 19 missed answers had it at rank 1-3 on the
    # rewording, data/eval/klac/grades/diagnosis_20261107.jsonl). Read after the pointed
    # articles; kept out of vector_results so the trust signals are measured as before.
    reworded_results: list[dict[str, Any]] = field(default_factory=list)

    def pointed(self) -> list[dict[str, Any]]:
        """Articles found by something naming them: the rewording (an article outright, or
        a law whose closest article was then found), then a web search."""
        return [*self.guessed_results, *self.scoped_results, *self.web_results]

    def answer_precedents(self, limit: int = SEARCH_PRECEDENTS) -> list[str]:
        """Ids of the precedents the answer is given besides the confirmed sources: those
        closest to the rewording, then up to limit cases of the search hits, closest to
        the question first, one chunk per case."""
        ids = [result["id"] for result in self.reworded_results]
        cases = {
            r["metadata"].get("document_id") or r["metadata"].get("source_path") or r["id"]
            for r in self.reworded_results
        }
        hits = sorted(
            (r for r in self.vector_results if r["metadata"].get("authority_type") == "precedent"),
            key=lambda result: result.get("distance", 1.0),
        )
        added = 0
        for result in hits:
            case = result["metadata"].get("document_id") or result["metadata"].get("source_path") or result["id"]
            if added == limit:
                break
            if case in cases:
                continue
            cases.add(case)
            ids.append(result["id"])
            added += 1
        return ids

    def ranked(self) -> list[dict[str, Any]]:
        """Search hits and pointed-to articles, closest to the question first."""
        return sorted(
            {result["id"]: result for result in [*self.pointed(), *self.vector_results]}.values(),
            key=lambda result: result.get("distance", 1.0),
        )

    def for_reading(self, max_pointed: int = MAX_POINTED_READ) -> list[dict[str, Any]]:
        """The sources in the order the reader (verify.py) takes them: web-named articles
        first (a second reading after a web search is for them), then the articles the
        question or its rewording pointed at, closest to the question first but at most
        max_pointed of them, then the rest in screen order, then the remaining pointed
        ones. Up to five guesses and four law-scoped articles could otherwise fill every
        place the reader has (verify.MAX_SOURCES) and leave the search hits unread."""
        web_ids = {result["id"] for result in self.web_results}
        pointed_ids = {r["id"] for r in [*self.article_results, *self.guessed_results, *self.scoped_results]}
        sources = self.sources()
        pointed = sorted(
            (s for s in sources if s["id"] in pointed_ids and s["id"] not in web_ids),
            key=lambda s: s.get("distance", 0.0),
        )
        first, later = pointed[:max_pointed], pointed[max_pointed:]
        reworded_ids = {result["id"] for result in self.reworded_results} - pointed_ids - web_ids
        reworded = [s for s in sources if s["id"] in reworded_ids]
        early, late = reworded[:REWORDED_READ_EARLY], reworded[REWORDED_READ_EARLY:]
        others = [s for s in sources if s["id"] not in pointed_ids | web_ids | reworded_ids]
        return [*self.web_results, *first, *early, *others, *later, *late]

    def sources(self) -> list[dict[str, Any]]:
        """Every source once: named, guessed and web-named articles, ordinances found by
        title, vector hits, graph hits.

        The answer prompt numbers sources in this order, so position + 1 is the
        [n] marker the model writes.
        """
        return list(
            {
                source["id"]: source
                for source in [
                    *self.article_results,
                    *self.guessed_results,
                    *self.scoped_results,
                    *self.web_results,
                    *self.title_results,
                    *self.vector_results,
                    *self.reworded_results,
                    *self.graph_results,
                ]
            }.values()
        )


def find_named_articles(
    question: str, graph: KnowledgeGraph, chunk_store: Any, max_articles: int | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """Chunks of the articles a text names that exist in the data, and law names in
    it the data does not have. max_articles keeps only the first articles named."""
    if chunk_store is None:
        return [], []
    named, unknown = graph.question_articles(question)
    results: list[dict[str, Any]] = []
    for title, article in list(dict.fromkeys(named))[:max_articles]:
        chunks = [
            record
            for raw_title in graph.raw_titles(title)
            for record in chunk_store.find_article(raw_title, article)
            if not record["is_short"]
        ]
        results.extend(
            {"id": record["id"], "text": record["text"], "metadata": record["metadata"]}
            for record in chunks[:MAX_CHUNKS_PER_ARTICLE]
        )
    return results, unknown


def find_named_cases(question: str, chunk_store: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Chunks of the precedents a question names by case number ("2019다12345"), and
    the numbers the data does not have. A precedent's name ("손해배상(기)") is shared by
    thousands of cases, so only its number says which one is meant."""
    if chunk_store is None or not hasattr(chunk_store, "precedent_paths"):
        return [], []
    codes = chunk_store.case_codes()
    if not codes:
        return [], []
    # A four-digit year ("2019다 12345") is a case number. A two-digit one is read only
    # in a question about a court ruling, without spaces: a car plate ("34나 1234") has
    # the same shape, and some collide with real case numbers.
    code = "(" + "|".join(sorted(map(re.escape, codes), key=len, reverse=True)) + ")"
    patterns = [r"(?<!\d)(\d{4})" + code + r"\s?(\d{1,7})(?!\d)"]
    if PRECEDENT_WORDS.search(question):
        patterns.append(r"(?<!\d)(\d{2})" + code + r"(\d{1,7})(?!\d)")
    results: list[dict[str, Any]] = []
    unknown: list[str] = []
    for match in (m for pattern in patterns for m in re.finditer(pattern, question)):
        number = "".join(match.groups())
        paths = chunk_store.precedent_paths(number)
        if not paths:
            unknown.append(number)
        for path in paths[:1]:
            records = [r for r in chunk_store.find_by_source_path(path) if not r["is_short"]]
            results.extend(
                {"id": r["id"], "text": r["text"], "metadata": r["metadata"]} for r in records[:MAX_CHUNKS_PER_CASE]
            )
    return results, list(dict.fromkeys(unknown))


# Titles taken and their articles kept: the closest few, placed where the reader looks first.
MAX_TITLES = 3
MAX_TITLE_RESULTS = 2
# A title must name this much of the question's subject (regions.subject_match): one
# word found whole, or a three-letter piece of one.
MIN_TITLE_MATCH = 3
# Similarity 0.40: an article found by title but further from the question than this
# would push closer search hits out of the reader's places (2026-10-31 review).
MAX_TITLE_DISTANCE = 0.60


def find_titled_ordinances(
    question: str, regions: list[str], chunk_store: Any, distances: Distances, exclude: set[str]
) -> list[dict[str, Any]]:
    """Articles of the place's ordinances whose titles name what the question asks about.
    Searched by similarity alone, an ordinance on the subject was often not among the
    closest: its articles read like any other council's (19 of 37 ordinance questions lost
    the right one there, 2026-10-31). Titles say what an ordinance is for."""
    if not regions or chunk_store is None or not hasattr(chunk_store, "ordinance_titles"):
        return []
    # On a tie, a district's own ordinance before its city's (_본청), then the shorter title.
    scored = sorted(
        {
            (subject_match(question, title), title, path)
            for region in regions
            for title, path in chunk_store.ordinance_titles(region)
        },
        key=lambda item: (-item[0], "/_" in item[2], len(item[1])),
    )
    paths = [path for score, _, path in scored[:MAX_TITLES] if score >= MIN_TITLE_MATCH]
    records = [
        record
        for path in paths
        for record in chunk_store.find_by_source_path(path)
        if not record["is_short"] and record["id"] not in exclude
    ]
    measured = distances([record["id"] for record in records]) if records else {}
    # Read before the search hits, so only articles about as close as those take a place.
    ranked = sorted(
        (r for r in records if measured.get(r["id"], 1.0) <= MAX_TITLE_DISTANCE), key=lambda r: measured[r["id"]]
    )
    return [
        {"id": r["id"], "text": r["text"], "metadata": r["metadata"], "distance": measured[r["id"]]}
        for r in ranked[:MAX_TITLE_RESULTS]
    ]


# Articles kept from the laws the rewording named, over all those laws: the closest
# three to the rewording put the right article among the candidates for 51 of 71
# questions, five for 54 (2026-11-04 analysis). Four, so that with the guessed articles
# they stay within the places the reader checks (verify.MAX_SOURCES).
MAX_SCOPED_RESULTS = 4
# Laws searched article by article; a model that names more is guessing.
MAX_SCOPED_LAWS = 3
# Chunks of one law ranked; a code (민법: 1,100 articles) is read only this far.
MAX_LAW_CHUNKS = 2000


def law_titles(names: list[str], graph: KnowledgeGraph) -> list[str]:
    """The stored titles behind law names a model wrote ("근로기준법 시행령", "「민법」"),
    the ones the data has, in the order given and once each."""
    titles: list[str] = []
    for name in names:
        cleaned = normalize_title(re.sub(r"[「」『』\"']", "", name).strip())
        if not cleaned:
            continue
        for raw in graph.raw_titles(cleaned):
            if raw not in titles:
                titles.append(raw)
    return titles


def find_scoped_articles(
    laws: list[str],
    graph: KnowledgeGraph,
    chunk_store: Any,
    rank: Distances,
    exclude: set[str],
    max_results: int = MAX_SCOPED_RESULTS,
) -> list[dict[str, Any]]:
    """The articles of the named laws closest to the question's rewording.

    laws are names a model wrote (rewrite.Interpretation.laws, and the laws of its
    articles). rank measures chunk ids against the rewording, whose legal wording
    ("수습 근로자의 최저임금액") sits closer to an article's heading than the everyday
    question does. The caller re-measures what is kept against the question as asked,
    so trust scores it on the same scale as every other hit."""
    if chunk_store is None or not hasattr(chunk_store, "law_article_ids") or not laws:
        return []
    titles = law_titles(laws, graph)[:MAX_SCOPED_LAWS]
    ids = list(
        dict.fromkeys(
            chunk_id
            for title in titles
            for chunk_id in chunk_store.law_article_ids(title, MAX_LAW_CHUNKS)
            if chunk_id not in exclude
        )
    )
    if not ids:
        return []
    measured = rank(ids)
    closest = sorted((i for i in ids if i in measured), key=lambda i: measured[i])[:max_results]
    records = {record["id"]: record for record in chunk_store.get(closest)}
    return [
        {"id": i, "text": records[i]["text"], "metadata": records[i]["metadata"], "rewording_distance": measured[i]}
        for i in closest
        if i in records
    ]


def _quota(top_k: int, share: float) -> int:
    return max(1, round(top_k * share))


def search_groups(question: str, regions: list[str] | None = None) -> Groups:
    if regions:
        return REGION_SEARCH_GROUPS
    return LOCAL_SEARCH_GROUPS if asks_local(question) else SEARCH_GROUPS


def split_search(
    search: Search, top_k: int, groups: Groups = SEARCH_GROUPS, regions: list[str] | None = None
) -> list[dict[str, Any]]:
    """Search each source group with its own quota; closest first across groups.

    With regions, ordinances come from those governments only. If that finds none
    (a collection indexed before 2026-10-30 has no region field; the team snapshot
    has it), they are searched everywhere as before."""
    results: list[dict[str, Any]] = []
    for authority_types, share in groups:
        quota = _quota(top_k, share)
        found = search(quota, authority_types, regions) if regions and "ordinance" in authority_types else []
        results.extend(found or search(quota, authority_types))
    return sorted(results, key=lambda result: result.get("distance", 1.0))


def cap_per_group(
    results: list[dict[str, Any]], top_k: int, groups: Groups = SEARCH_GROUPS
) -> list[dict[str, Any]]:
    """The closest results of each source group, at most its quota; closest first.
    Results of a type no group searches (a web result) are kept as they are."""
    kept: list[dict[str, Any]] = []
    for authority_types, share in groups:
        group = [r for r in results if r["metadata"].get("authority_type") in authority_types]
        kept.extend(sorted(group, key=lambda r: r.get("distance", 1.0))[: _quota(top_k, share)])
    grouped = {t for types, _ in groups for t in types}
    kept.extend(r for r in results if r["metadata"].get("authority_type") not in grouped)
    return sorted(kept, key=lambda result: result.get("distance", 1.0))


def retrieve(
    question: str,
    search: Search,
    vector_store: Any,
    graph: KnowledgeGraph,
    chunk_store: Any,
    top_k: int = 5,
    rewritten: Search | None = None,
    guessed_articles: list[str] | None = None,
    distances: Distances | None = None,
    regions: list[str] | None = None,
    laws: list[str] | None = None,
    rewording_distances: Distances | None = None,
) -> Retrieval:
    """rewritten searches the question's legal rewording and guessed_articles are the
    articles it names; both need distances, which re-measures what they found against
    the question as asked, so every result is ranked and trusted on the same scale.
    laws are the laws the rewording named (with those of guessed_articles): their
    articles are ranked by rewording_distances (against the rewording) and the closest
    few kept (find_scoped_articles). regions are the ordinance folders to keep to
    (regions.region_keys)."""
    article_results, unknown = find_named_articles(question, graph, chunk_store)
    case_results, unknown_cases = find_named_cases(question, chunk_store)
    article_results += [r for r in case_results if r["id"] not in {a["id"] for a in article_results}]
    unknown += unknown_cases
    groups = search_groups(question, regions)
    pool = {result["id"]: result for result in split_search(search, top_k, groups, regions)}
    guessed_results: list[dict[str, Any]] = []
    extra: list[dict[str, Any]] = []
    if distances is not None and (rewritten is not None or guessed_articles):
        extra = split_search(rewritten, top_k, groups, regions) if rewritten is not None else []
        named_ids = {result["id"] for result in article_results}
        guessed = [
            result
            for result in find_named_articles(" ".join(guessed_articles or []), graph, chunk_store)[0]
            if result["id"] not in named_ids
        ]
        new_ids = list(dict.fromkeys(r["id"] for r in [*extra, *guessed] if r["id"] not in pool))
        measured = distances(new_ids) if new_ids else {}
        for result in extra:
            if result["id"] not in pool and result["id"] in measured:
                pool[result["id"]] = {**result, "distance": measured[result["id"]]}
        guessed_results = sorted(
            (
                {**result, "distance": pool[result["id"]]["distance"] if result["id"] in pool else measured.get(result["id"], 1.0)}
                for result in guessed
            ),
            key=lambda result: result["distance"],
        )
    vector_results = cap_per_group(list(pool.values()), top_k, groups)
    kept_ids = {result["id"] for result in [*article_results, *guessed_results, *vector_results]}
    # Closest to the rewording first, one chunk per case; each keeps its distance to the
    # question (from pool, or measured now) so trust and ranking see one scale.
    reworded_results: list[dict[str, Any]] = []
    if rewritten is not None and distances is not None:
        cases: dict[str, dict[str, Any]] = {}
        for result in rewritten(REWORDED_SEARCH_DEPTH, ("precedent",)):
            metadata = result["metadata"]
            cases.setdefault(metadata.get("document_id") or metadata.get("source_path") or result["id"], result)
        closest = [r for r in list(cases.values())[:REWORDED_PRECEDENTS] if r["id"] not in kept_ids]
        missing = [r["id"] for r in closest if r["id"] not in pool]
        measured = distances(missing) if missing else {}
        reworded_results = [
            pool.get(r["id"]) or {**r, "distance": measured.get(r["id"], 1.0)} for r in closest
        ]
    scoped_results: list[dict[str, Any]] = []
    scope = list(dict.fromkeys([*(laws or []), *_law_names(guessed_articles or [], graph)]))
    if scope and distances is not None and rewording_distances is not None:
        exclude = {r["id"] for r in [*article_results, *guessed_results, *vector_results]}
        found = find_scoped_articles(scope, graph, chunk_store, rewording_distances, exclude)
        measured = distances([r["id"] for r in found]) if found else {}
        scoped_results = sorted(
            ({**result, "distance": measured.get(result["id"], 1.0)} for result in found),
            key=lambda result: result["distance"],
        )
    seen = {
        result["id"]
        for result in [*article_results, *guessed_results, *scoped_results, *vector_results, *reworded_results]
    }
    title_results = (
        find_titled_ordinances(question, list(regions or []), chunk_store, distances, seen)
        if regions and distances is not None
        else []
    )
    seen |= {result["id"] for result in title_results}
    graph_ids = [chunk_id for chunk_id in graph.expand(sorted(seen)) if chunk_id not in seen]
    return Retrieval(
        vector_results=vector_results,
        graph_results=vector_store.get(graph_ids) if graph_ids else [],
        article_results=article_results,
        unknown_laws=unknown,
        guessed_results=guessed_results,
        scoped_results=scoped_results,
        title_results=title_results,
        reworded_results=reworded_results,
        regions=list(regions or []),
    )


def _law_names(articles: list[str], graph: KnowledgeGraph) -> list[str]:
    """The laws of articles a model named ("최저임금법 제6조" -> "최저임금법"), as the graph
    reads them, so the wrong article number still points at the right law."""
    named, _ = graph.question_articles(" ".join(articles))
    return list(dict.fromkeys(title for title, _ in named))
