from types import SimpleNamespace

from legal_agentic_rag.retrieval import Retrieval
from legal_agentic_rag.trust import assess_trust
from legal_agentic_rag.verify import MAX_SOURCES, Verification, excerpt, parse_verification, verify
from claude_fake import FakeClaude, user_text


def _source(chunk_id, title="근로기준법", text="##### 제26조 (해고의 예고)\n사용자는 근로자를 해고하려면 적어도 30일 전에 예고를 하여야 한다.", authority_type="statute"):
    return {"id": chunk_id, "text": text, "distance": 0.4, "metadata": {"document_title": title, "authority_type": authority_type}}


def _client(content):
    return FakeClaude(other=content)


def test_excerpt_names_the_law_and_article_heading():
    assert excerpt(_source("a")).startswith("근로기준법 제26조 (해고의 예고)\n사용자는 근로자를 해고하려면")


def test_numbers_map_back_to_checked_sources_and_bad_numbers_are_dropped():
    assert parse_verification('{"supporting": [2, 2, 9, "1"]}', ["a", "b"]) == Verification(["b"], ["a", "b"])
    assert parse_verification("nope", ["a"]) == Verification()


def test_verify_checks_at_most_max_sources_and_skips_web():
    sources = [_source("web", authority_type="web")] + [_source(f"s{i}") for i in range(MAX_SOURCES + 2)]

    reply = '{"supporting": [{"n": 1, "quote": "적어도 30일 전에 예고를 하여야 한다"}]}'
    result = verify("해고 며칠 전?", sources, _client(reply), "gpt-4o-mini")

    assert result.checked == [f"s{i}" for i in range(MAX_SOURCES)]
    assert result.supporting == ["s0"]
    assert result.quotes == {"s0": "적어도 30일 전에 예고를 하여야 한다"}


def test_a_case_s_facts_and_findings_reach_the_reader():
    sent = []

    def read(kwargs):
        sent.append(user_text(kwargs))
        return '{"supporting": []}'

    client = FakeClaude(other=read)
    facts = ["서면 통지: 아니요", "판단(규칙): 서면으로 받지 않은 해고는 효력이 없습니다(근로기준법 제27조)."]

    verify("사장님이 문자로 나오지 말래요.", [_source("a")], client, "gpt-4o-mini", facts)
    verify("해고 며칠 전?", [_source("a")], client, "gpt-4o-mini")

    assert "이 사람의 사정:\n- 서면 통지: 아니요\n- 판단(규칙): 서면으로" in sent[0]
    assert "이 사람의 사정" not in sent[1]


def test_a_source_counts_only_with_a_quote_found_in_its_text():
    excerpts = [excerpt(_source("a")), excerpt(_source("b"))]
    reply = (
        '{"supporting": [{"n": 1, "quote": "해고하려면 적어도 30일 전에 **예고**를 하여야 한다."},'
        ' {"n": 2, "quote": "60일 전에 알려야 한다"}, {"n": 2, "quote": "제26조"}, 2]}'
    )

    result = parse_verification(reply, ["a", "b"], excerpts)

    # Spacing and markup aside, the first quote is in the text; the second is made up,
    # the third too short to say anything, the bare number has no quote.
    assert result.supporting == ["a"]


def test_a_check_that_fails_twice_says_so_instead_of_passing_for_no_check():
    client = FakeClaude()
    result = verify("질문", [_source("a")], client, "claude-sonnet-5-5")
    assert result.ran is False and result.failed is True
    assert len(client.calls) == 2  # tried again once


def test_a_reply_that_is_not_the_json_asked_for_is_tried_again():
    quote = "사용자는 근로자를 해고하려면 적어도 30일 전에 예고를 하여야 한다."
    replies = iter(['{"supporting": [{"n": 1, "quote": "잘린', '{"supporting": [{"n": 1, "quote": "%s"}]}' % quote])
    result = verify("해고 며칠 전?", [_source("a")], _client(lambda kwargs: next(replies)), "claude-sonnet-5-5")
    assert result.supporting == ["a"] and result.failed is False

    broken = verify("해고 며칠 전?", [_source("a")], _client('{"supporting": "none"}'), "claude-sonnet-5-5")
    assert broken.failed is True and broken.supporting == []


def test_an_unread_check_withholds_where_no_check_at_all_would_answer():
    retrieval = Retrieval(vector_results=[_source("a"), _source("b") | {"distance": 0.5}], guessed_results=[_source("g")])
    assert assess_trust(retrieval, 0.45).trust_score >= 0.45
    unread = assess_trust(retrieval, 0.45, Verification(failed=True))
    assert unread.trust_score == 0.3 and unread.label == "insufficient"
    assert {"code": "verify_failed"} in unread.reason_codes


def test_a_quote_matches_across_the_two_ways_the_same_hanja_is_stored():
    # The statute holds U+F901 (a compatibility form of 更); a model writes U+66F4.
    stored = "임차인에게 갱신거절(更新拒絶)의 통지를 하지 아니한 경우에는 다시 임대차한 것으로 본다."
    source = _source("a", "주택임대차보호법", f"##### 제6조 (계약의 갱신)\n{stored}")
    quote = stored.replace("更", "更")
    assert quote != stored
    reply = '{"supporting": [{"n": 1, "quote": "%s"}]}' % quote
    assert parse_verification(reply, ["a"], [excerpt(source)]).supporting == ["a"]


def test_no_confirmed_source_caps_the_trust_score():
    retrieval = Retrieval(vector_results=[_source("a")], guessed_results=[{**_source("g"), "distance": 0.5}])

    confirmed = assess_trust(retrieval, 0.35, Verification(["a"], ["a", "g"]))
    rejected = assess_trust(retrieval, 0.35, Verification([], ["a", "g"]))

    assert confirmed.trust_score > 0.35 and confirmed.supporting == ["a"]
    assert rejected.trust_score == 0.3
    assert {"code": "not_verified", "checked": 2} in rejected.reason_codes


def test_a_guessed_article_the_reader_confirms_raises_the_score():
    # Formal statute wording: far from the everyday question, so similarity alone is low.
    guessed = {**_source("g"), "distance": 0.67}
    retrieval = Retrieval(vector_results=[_source("rule", "어느 기관 당직 규정", authority_type="administrative_rule")], guessed_results=[guessed])

    assessment = assess_trust(retrieval, 0.45, Verification(["g"], ["g", "rule"]))

    assert assessment.confirmed_article is True
    assert assessment.trust_score == 0.6
    assert assessment.label == "moderate"
    assert assessment.reason_codes == []
