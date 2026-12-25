"""Decide whether retrieved sources are good enough to answer from.

The score combines four signals, weighted on the evaluation set
(data/eval/legal_eval_v1.jsonl, see scripts/evaluate_trust.py --rewrite):

- guessed (40%): how close to the question the best article named by the
  question's legal rewording is (retrieval.guessed_results), or the closest article
  of a law it named (retrieval.scoped_results). With rewording on,
  this was the signal that best separated questions whose expected source was
  found from those whose source was missed (AUC 0.72). No such article: 0.
- relevance (20%): cosine similarity of the best hit. Since every question now
  finds something about as close, it alone no longer separates them (AUC 0.50).
- distinctiveness (20%): how far the best hit stands above the weakest hit of
  its own source group (statutes, precedents, other rules; see GROUPS and
  retrieval.SEARCH_GROUPS). Comparing across groups would always look distinct,
  since each group is searched apart.
- authority (20%): the kind of the best hit (statute > precedent > ordinance > rule).

agreement (how many top hits share the best one's document) is still reported
and drives the "scattered" reason, but no longer adds to the score.

A model then reads the top sources (verify.py):

- none answers the question: the score is capped below the threshold. Similarity
  cannot tell a statute in formal language from a look-alike agency rule; a
  reader can.
- an article the rewording named is one it confirms: two independent readings
  agree, so the score is raised to at least CONFIRMED_FLOOR. This answers
  "회사가 직원을 해고하려면 며칠 전에 미리 알려야 하나요?" from 근로기준법
  제26조, whose formal wording sits at only 0.33 similarity to the question.

On the evaluation set (threshold 0.45) this answered 72 instead of 66 of 165
everyday questions with their expected source found, answered 29% of those whose
expected source was missed (was 29%), and scored all 10 unanswerable ones below the
threshold (withheld then; since D-26 they are answered with a warning).

Articles a web search named (the orchestrator's fallback below the threshold) count
only once the reader confirms one: unlike the rewording, the web is not a reading of
the question we chose, so its articles add to the guessed signal only when they are
among the supporting sources (and not at all when the check did not run). The web
text itself never counts, since nothing checks it.

An article the question names outright ("민법 제750조") that exists in the data
counts as an exact match. A law name that does not exist caps the score below
the threshold. The graph's reference-resolution rate is no longer used: on the
evaluation set it did not separate found from missed sources at all.

A source of another government or agency than the question names never counts as
support: ordinances and agency rules are written alike everywhere, and a reader
confirmed 울산 동구's rule for a question about 남동구, 외교부's for one about 법무부
(6 of 22 wrong answers, docs/evaluation/missed-but-answered.md). When only
such sources were confirmed, the score is capped like an unconfirmed one
("named_source_missing").
"""

from dataclasses import asdict, dataclass, field, replace
from typing import Any

from legal_agentic_rag.article_dates import is_scheduled
from legal_agentic_rag.reasons import developer_reason
from legal_agentic_rag.regions import agency_of, region_of, subject_match
from legal_agentic_rag.retrieval import Retrieval
from legal_agentic_rag.verify import Verification

AUTHORITY_WEIGHTS = {
    "statute": 1.0,
    "precedent": 0.85,
    "ordinance": 0.70,
    "administrative_rule": 0.60,
    "web": 0.30,
}
WEIGHTS = {"guessed": 0.4, "relevance": 0.2, "distinctiveness": 0.2, "authority": 0.2}
RELEVANCE_FLOOR = 0.45  # similarity that counts as no relevance
RELEVANCE_FULL = 0.70  # similarity that counts as full relevance
DISTINCT_FULL = 0.10  # best-minus-weakest-in-group similarity gap that counts as fully distinct
# An article is a whole provision, so it sits further from a short question than a
# matching sentence would: 0.30 similarity counts as none, 0.45 as full.
GUESS_FLOOR = 0.30
GUESS_FULL = 0.45
SUFFICIENT_SCORE = 0.70  # at or above: "sufficient"; between threshold and this: "moderate"
UNKNOWN_LAW_CAP = 0.30
NOT_VERIFIED_CAP = 0.30
CONFIRMED_FLOOR = 0.60
# Every source backing the answer is a version not yet in force: still answered (the
# answer must give the date, prompts.answer_prompt), but never shown as "sufficient".
# 17 of 23 wrong legal statements in the Claude re-run of 2026-10-26 answered from
# such versions as if current.
SCHEDULED_CAP = 0.65


@dataclass(frozen=True)
class TrustAssessment:
    trust_score: float
    threshold: float
    label: str  # "sufficient" | "moderate" | "insufficient"
    relevance: float
    distinctiveness: float
    agreement: float
    authority: float
    exact_match: bool
    guessed: float = 0.0
    # Sources a model read and judged to answer the question (chunk ids); None when
    # the check did not run.
    supporting: list[str] | None = None
    # A guessed article was among them: the rewording and the reading agree.
    confirmed_article: bool = False
    # Machine-readable reasons, worded in reasons.REASONS, e.g.
    # {"code": "low_relevance", "similarity": 0.51}.
    reason_codes: list[dict[str, Any]] = field(default_factory=list)
    # Developer-facing summary kept in audit logs.
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clip(value: float) -> float:
    return max(0.0, min(1.0, value))


def _weight(result: dict[str, Any]) -> float:
    return AUTHORITY_WEIGHTS.get(result["metadata"].get("authority_type", "web"), AUTHORITY_WEIGHTS["web"])


# Source groups for distinctiveness. Ordinances and administrative rules count as
# one group, as they did when the weights were fitted, whether or not a question
# searches them apart.
GROUPS: tuple[tuple[str, ...], ...] = (("statute",), ("precedent",), ("ordinance", "administrative_rule"))


def _group(result: dict[str, Any]) -> int:
    authority_type = result["metadata"].get("authority_type")
    return next((index for index, types in enumerate(GROUPS) if authority_type in types), len(GROUPS))


def shares_subject(question: str, title: str) -> bool:
    """The title names something the question asks about (regions.subject_match). A
    same-place ordinance on another subject that a reader passed ("문경시 체육시설 … 조례"
    for a question on a factory site's permit) does not."""
    return subject_match(question, title) > 0


def off_scope(
    sources: list[dict[str, Any]], regions: list[str], agencies: list[str]
) -> list[dict[str, Any]]:
    """The sources of another government or agency than the question names: an
    ordinance outside regions ("대구광역시/동구"), a rule issued outside agencies."""
    return [
        source
        for source in sources
        if (regions and source["metadata"].get("authority_type") == "ordinance"
            and region_of(source["metadata"].get("source_path", "")) not in regions)
        or (agencies and source["metadata"].get("authority_type") == "administrative_rule"
            and not set(agency_of(source["metadata"].get("source_path", ""))) & set(agencies))
    ]


def _named(retrieval: Retrieval, agencies: list[str]) -> list[str]:
    """The places and agencies the question named, as said to the person."""
    places = dict.fromkeys(key.split("/")[1] if not key.split("/")[1].startswith("_") else key.split("/")[0]
                           for key in retrieval.regions)
    return [*places, *agencies]


def assess_trust(
    retrieval: Retrieval,
    threshold: float = 0.45,
    verification: Verification | None = None,
    agencies: list[str] | None = None,
    question: str = "",
) -> TrustAssessment:
    """agencies are the ministries and agencies the question names (regions.named_agencies);
    the places it names are retrieval.regions. question lets a confirmed ordinance of that
    place count as confirmed when its title is on the question's subject (shares_subject)."""
    dropped: list[str] = []
    if verification is not None and verification.supporting and (retrieval.regions or agencies):
        by_id = {source["id"]: source for source in retrieval.sources()}
        dropped = [
            source["id"]
            for source in off_scope(
                [by_id[i] for i in verification.supporting if i in by_id], retrieval.regions, agencies or []
            )
        ]
        if dropped:
            verification = replace(
                verification,
                supporting=[i for i in verification.supporting if i not in dropped],
                quotes={i: q for i, q in verification.quotes.items() if i not in dropped},
            )
    supporting = set(verification.supporting) if verification is not None else set()
    unconfirmed_web = {r["id"] for r in retrieval.web_results} - supporting
    ranked = [
        result
        for result in retrieval.ranked()
        if result["metadata"].get("authority_type") != "web"
        and "distance" in result
        and result["id"] not in unconfirmed_web
    ]
    codes: list[dict[str, Any]] = []
    exact = bool(retrieval.article_results)
    # The rewording's guesses (articles, and the closest articles of the laws it named),
    # and the web's only where the reader confirmed them.
    pointed = [
        *retrieval.guessed_results,
        *retrieval.scoped_results,
        *(r for r in retrieval.web_results if r["id"] in supporting),
    ]
    guessed = max(
        (
            _clip((1.0 - result["distance"] - GUESS_FLOOR) / (GUESS_FULL - GUESS_FLOOR))
            for result in pointed
            if "distance" in result
        ),
        default=0.0,
    )
    if exact:
        relevance = distinctiveness = agreement = guessed = 1.0
        authority = max(_weight(result) for result in retrieval.article_results)
    elif ranked:
        similarities = [1.0 - result["distance"] for result in ranked]
        best_title = ranked[0]["metadata"].get("document_title")
        same_document = sum(result["metadata"].get("document_title") == best_title for result in ranked)
        relevance = _clip((similarities[0] - RELEVANCE_FLOOR) / (RELEVANCE_FULL - RELEVANCE_FLOOR))
        group = _group(ranked[0])
        group_similarities = [
            similarity for similarity, result in zip(similarities, ranked) if _group(result) == group
        ]
        distinctiveness = (
            _clip((similarities[0] - group_similarities[-1]) / DISTINCT_FULL)
            if len(group_similarities) > 1
            else 0.0
        )
        agreement = _clip((same_document - 1) / 2)
        authority = _weight(ranked[0])
        if relevance < 0.4:
            codes.append({"code": "low_relevance", "similarity": round(similarities[0], 4)})
        if authority < AUTHORITY_WEIGHTS["ordinance"]:
            codes.append({"code": "low_authority", "authority_type": ranked[0]["metadata"].get("authority_type")})
        if same_document == 1 and distinctiveness < 0.3:
            codes.append({"code": "scattered", "documents": len({r["metadata"].get("document_title") for r in ranked})})
        if guessed == 0.0:
            codes.append({"code": "no_article"})
    else:
        relevance = distinctiveness = agreement = authority = 0.0
        codes.append({"code": "no_results"})

    score = sum(
        WEIGHTS[name] * value
        for name, value in (
            ("guessed", guessed),
            ("relevance", relevance),
            ("distinctiveness", distinctiveness),
            ("authority", authority),
        )
    )
    if retrieval.unknown_laws and not exact:
        score = min(score, UNKNOWN_LAW_CAP)
        codes.insert(0, {"code": "unknown_law", "names": retrieval.unknown_laws})
    # An article the person named is the answer by definition; anything else needs
    # a source the model confirmed. Two independent readings agree when the rewording
    # named the confirmed article, or when the confirmed source is an ordinance of the
    # place asked about, its answering sentence found in it (verify.py) and its title on
    # the question's subject: the rewording almost never names an ordinance, so 7 of 37
    # ordinance questions were withheld with their answer confirmed (2026-10-31).
    local = {
        result["id"]
        for result in retrieval.sources()
        if result["id"] in (verification.quotes if verification is not None else {})
        and region_of(result["metadata"].get("source_path", "")) in retrieval.regions
        and shares_subject(question, result["metadata"].get("document_title", ""))
    }
    confirmed = bool(
        verification is not None
        and ({result["id"] for result in pointed} | local) & supporting
    )
    if verification is not None and verification.failed and not exact:
        # The reading could not be had (verify.py): without it the signals alone put most
        # questions with a guessed article at 0.7-0.9 "sufficient", read or not.
        score = min(score, NOT_VERIFIED_CAP)
        codes.append({"code": "verify_failed"})
    elif verification is not None and verification.ran and not verification.supporting and not exact:
        score = min(score, NOT_VERIFIED_CAP)
        codes.append(
            {"code": "named_source_missing", "names": _named(retrieval, agencies or [])}
            if dropped
            else {"code": "not_verified", "checked": len(verification.checked)}
        )
    elif confirmed and not retrieval.unknown_laws:
        score = max(score, CONFIRMED_FLOOR)
    backing = _backing(retrieval, supporting, exact)
    if backing and all(is_scheduled(source["metadata"].get("effective_date")) for source in backing):
        score = min(score, SCHEDULED_CAP)
        codes.append(
            {"code": "scheduled_only", "dates": sorted({s["metadata"]["effective_date"] for s in backing})}
        )
    score = round(score, 4)
    # Reasons that explain a low score do not apply once the score was raised.
    if confirmed and score >= threshold:
        codes = [code for code in codes if code["code"] not in {"low_relevance", "low_authority", "scattered", "no_article"}]
    if score < threshold:
        codes.append({"code": "below_threshold", "score": score, "threshold": threshold})
    label = (
        "sufficient" if score >= max(SUFFICIENT_SCORE, threshold)
        else "moderate" if score >= threshold
        else "insufficient"
    )
    return TrustAssessment(
        trust_score=score,
        threshold=threshold,
        label=label,
        relevance=round(relevance, 4),
        distinctiveness=round(distinctiveness, 4),
        agreement=round(agreement, 4),
        authority=round(authority, 4),
        exact_match=exact,
        guessed=round(guessed, 4),
        supporting=list(verification.supporting) if verification and verification.ran else None,
        confirmed_article=confirmed,
        reason_codes=codes,
        reasons=[developer_reason(code) for code in codes],
    )


def _backing(retrieval: Retrieval, supporting: set[str], exact: bool) -> list[dict[str, Any]]:
    """The sources the answer rests on: those the reader confirmed, else the articles
    the person named."""
    sources = retrieval.sources()
    confirmed = [source for source in sources if source["id"] in supporting]
    return confirmed or (list(retrieval.article_results) if exact else [])

