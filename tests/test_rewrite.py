from types import SimpleNamespace

from legal_agentic_rag.rewrite import Interpretation, interpret, parse_interpretation
from claude_fake import FakeClaude


def test_parse_keeps_query_laws_and_at_most_five_articles():
    content = (
        '{"query": "해고의 예고 기간", "laws": ["근로기준법", " ", "근로기준법", "근로기준법 시행령", "민법", "상법"],'
        ' "articles": ["근로기준법 제26조", " ", 3, "a", "b", "c", "d", "e"]}'
    )

    assert parse_interpretation("해고 며칠 전?", content) == Interpretation(
        "해고의 예고 기간", ["근로기준법 제26조", "a", "b", "c", "d"], ["근로기준법", "근로기준법 시행령", "민법"]
    )


def test_unusable_answers_fall_back_to_the_question():
    assert parse_interpretation("질문", "not json") == Interpretation("질문")
    assert parse_interpretation("질문", '["list"]') == Interpretation("질문")
    assert parse_interpretation("질문", '{"query": "", "articles": "근로기준법 제26조"}') == Interpretation("질문")


def test_interpret_survives_a_failing_model_call():
    assert interpret("질문", FakeClaude(), "claude-sonnet-5-5") == Interpretation("질문")


def test_interpret_reads_the_model_answer():
    # Claude may wrap the JSON in a code fence; it is read all the same.
    client = FakeClaude(other='```json\n{"query": "q", "articles": ["민법 제750조"]}\n```')

    assert interpret("질문", client, "claude-sonnet-5-5").articles == ["민법 제750조"]
    assert client.calls[0]["output_config"] == {"effort": "low"}
