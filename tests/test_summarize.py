from claude_fake import FakeClaude

from legal_agentic_rag.summarize import summarize

ANSWER = (
    "**결론** 해고일부터 3개월 안에 노동위원회에 구제신청을 할 수 있습니다. [1]\n"
    "**근거** 근로기준법 제28조 제2항: \"구제신청은 부당해고등이 있었던 날부터 3개월 이내에 하여야 한다.\" [1]"
)


def test_the_summary_is_written_from_the_answer_without_its_markers():
    claude = FakeClaude(other="한 줄 요약: 해고된 날부터 3개월 안에 신청하세요.\n- 노동위원회에 내요. [1]")
    result = summarize(claude, "model", ANSWER, "해고됐어요")
    assert result == {"summary": "한 줄 요약: 해고된 날부터 3개월 안에 신청하세요.\n- 노동위원회에 내요.", "dropped": 0}
    sent = claude.calls[0]["messages"][0]["content"]
    assert "한다.\" [1]" not in sent and "질문: 해고됐어요" in sent


def test_a_sentence_with_a_number_the_answer_lacks_is_dropped():
    claude = FakeClaude(other="한 줄 요약: 3개월 안에 신청하세요.\n- 비용은 5만원이에요.\n- 서면으로 내요.")
    result = summarize(claude, "model", ANSWER)
    assert result["summary"] == "한 줄 요약: 3개월 안에 신청하세요.\n- 서면으로 내요."
    assert result["dropped"] == 1
