from legal_agentic_rag.retrieval import Retrieval
from legal_agentic_rag.trust import assess_trust


def _hit(similarity, title="민법", authority_type="statute"):
    return {
        "id": f"{title}-{similarity}",
        "distance": 1 - similarity,
        "metadata": {"document_title": title, "authority_type": authority_type},
    }


def test_a_close_guessed_article_with_distinct_statute_hits_is_sufficient():
    retrieval = Retrieval(
        vector_results=[_hit(0.72), _hit(0.66), _hit(0.64), _hit(0.62, "형법"), _hit(0.60, "상법")],
        guessed_results=[_hit(0.50, "근로기준법")],
    )

    assessment = assess_trust(retrieval, 0.50)

    # guessed 1.0 (0.50 >= 0.45), relevance 1.0, distinct 1.0 (0.72 - 0.60 >= 0.10), authority 1.0
    assert assessment.trust_score == 1.0
    assert assessment.label == "sufficient"
    assert assessment.reason_codes == []


def test_without_a_guessed_article_good_hits_alone_are_not_enough():
    retrieval = Retrieval(vector_results=[_hit(0.72), _hit(0.66), _hit(0.60, "형법")])

    assessment = assess_trust(retrieval, 0.50)

    assert assessment.guessed == 0.0
    assert assessment.trust_score == 0.6  # relevance, distinctiveness and authority only
    assert {"code": "no_article"} in assessment.reason_codes


def test_unrelated_hits_are_withheld_with_reasons():
    retrieval = Retrieval(
        vector_results=[_hit(0.46, "가"), _hit(0.45, "나"), _hit(0.45, "다", "administrative_rule")]
    )

    assessment = assess_trust(retrieval, 0.50)

    assert assessment.label == "insufficient"
    assert [code["code"] for code in assessment.reason_codes] == [
        "low_relevance",
        "scattered",
        "no_article",
        "below_threshold",
    ]


def test_named_article_counts_as_exact_match():
    article = {"id": "civil-750", "metadata": {"document_title": "민법", "authority_type": "statute"}}

    assessment = assess_trust(Retrieval(vector_results=[_hit(0.5, "가")], article_results=[article]), 0.55)

    assert assessment.exact_match is True
    assert assessment.trust_score == 1.0


def test_unknown_law_caps_the_score():
    retrieval = Retrieval(vector_results=[_hit(0.72), _hit(0.60)], unknown_laws=["우주이민특별법"])

    assessment = assess_trust(retrieval, 0.55)

    assert assessment.trust_score == 0.3
    assert assessment.reason_codes[0] == {"code": "unknown_law", "names": ["우주이민특별법"]}


def test_web_results_do_not_count_as_evidence():
    web = {"id": "web", "distance": 0.0, "metadata": {"authority_type": "web"}}

    assessment = assess_trust(Retrieval(vector_results=[web]), 0.55)

    assert assessment.trust_score == 0.0
    assert assessment.reason_codes[0] == {"code": "no_results"}


def test_distinctiveness_compares_the_best_hit_within_its_own_source_group():
    # A far-off ordinance from its own search group must not make the statute look distinct.
    retrieval = Retrieval(
        vector_results=[
            _hit(0.70, "근로기준법"),
            _hit(0.69, "민법"),
            _hit(0.68, "대법원 판결", "precedent"),
            _hit(0.50, "어느 시 조례", "ordinance"),
        ]
    )

    assessment = assess_trust(retrieval, 0.55)

    assert assessment.distinctiveness == 0.1  # (0.70 - 0.69) / 0.10, not (0.70 - 0.50) / 0.10


def _dated(hit, effective_date):
    hit["metadata"]["effective_date"] = effective_date
    return hit


def test_an_answer_resting_only_on_versions_not_yet_in_force_is_never_sufficient():
    from legal_agentic_rag.verify import Verification

    scheduled = _dated(_hit(0.72, "최저임금법"), "2099-12-08")
    retrieval = Retrieval(
        vector_results=[scheduled, _hit(0.66), _hit(0.60, "형법")],
        guessed_results=[_dated(_hit(0.50, "최저임금법"), "2099-12-08")],
    )
    checked = Verification(supporting=[scheduled["id"]], checked=[scheduled["id"]])

    assessment = assess_trust(retrieval, 0.45, checked)

    assert assessment.trust_score == 0.65
    assert assessment.label == "moderate"
    assert {"code": "scheduled_only", "dates": ["2099-12-08"]} in assessment.reason_codes


def test_one_source_in_force_lifts_the_cap():
    from legal_agentic_rag.verify import Verification

    scheduled = _dated(_hit(0.72, "최저임금법"), "2099-12-08")
    current = _dated(_hit(0.66, "최저임금법"), "")
    retrieval = Retrieval(vector_results=[scheduled, current, _hit(0.60, "형법")], guessed_results=[_hit(0.50)])
    checked = Verification(supporting=[scheduled["id"], current["id"]], checked=[scheduled["id"], current["id"]])

    assessment = assess_trust(retrieval, 0.45, checked)

    assert assessment.label == "sufficient"
    assert all(code["code"] != "scheduled_only" for code in assessment.reason_codes)


def test_a_named_article_not_yet_in_force_is_capped():
    article = _dated(
        {"id": "law-13", "metadata": {"document_title": "근로기준법", "authority_type": "statute"}}, "2099-12-08"
    )

    assessment = assess_trust(Retrieval(vector_results=[_hit(0.5, "가")], article_results=[article]), 0.45)

    assert assessment.trust_score == 0.65
    assert assessment.reason_codes[0]["code"] == "scheduled_only"
