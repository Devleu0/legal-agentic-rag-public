"""Faults a review of 2026-11-10 found around the retrieval core: amounts and crafted
values people type, failures that are not a model's, numbers a check mistook, personal
numbers that went out unmasked."""

import pytest
from fastapi.testclient import TestClient

from legal_agentic_rag import llm, main
from legal_agentic_rag.answer_check import check_articles
from legal_agentic_rag.audit import AuditLog
from legal_agentic_rag.case import FACTS, MAX_QUESTION_CHARS, Case, _won, normalize_value
from legal_agentic_rag.masking import mask
from legal_agentic_rag.plan import RULE_PREFIX, contradicted_rules, make_plan
from legal_agentic_rag.summarize import summarize
from claude_fake import FakeClaude


def _source(title, article, text):
    return {
        "id": f"{title}{article}",
        "text": text,
        "metadata": {"document_title": title, "article_number": article, "authority_type": "statute"},
    }


LEASE_SOURCES = [
    _source("주택임대차보호법", "제3조의3", "##### 제3조의3 (임차권등기명령)\n임차인은 임차권등기명령을 신청할 수 있다."),
    _source("주택임대차보호법", "제3조의2", "##### 제3조의2 (보증금의 회수)\n집행개시요건에 관한 「민사집행법」 제41조에도 불구하고"),
    _source("주택임대차보호법", "제6조", "##### 제6조 (계약의 갱신)\n임대인이 갱신거절의 통지를 하지 아니한 경우"),
]


def test_a_bare_article_after_another_law_was_named_is_not_read_as_that_laws():
    answer = (
        "주택임대차보호법 제3조의2 제1항은 「민사집행법」 제41조에도 불구하고 반대의무의 이행을 요건으로 하지 않습니다. "
        "임차권등기명령은 제3조의3에 따라 신청하고, 묵시적 갱신은 제6조가 정합니다."
    )
    check = check_articles(answer, LEASE_SOURCES)
    assert check.unsupported == []
    assert ("주택임대차보호법", "제3조의3", "source") in [(m.law, m.article, m.status) for m in check.mentions]


def test_an_article_written_next_to_a_law_that_does_not_back_it_is_still_flagged():
    check = check_articles("민사집행법 제6조에 따라 신청합니다. 민법 제3조의3도 있습니다.", LEASE_SOURCES)
    assert [(m.law, m.article) for m in check.unsupported] == [("민사집행법", "제6조"), ("민법", "제3조의3")]


@pytest.mark.parametrize(
    "text, won",
    [
        ("5000만", "50000000"),
        ("3억 2천만원", "320000000"),
        ("1,200,000원", "1200000"),
        ("1억 2천", "120000000"),
        ("2억 5천", "250000000"),
        ("1억5000", "150000000"),
        ("1.5억", "150000000"),
        ("3.5천만", "35000000"),
        ("2.5천만원", "25000000"),
        ("약 300만원", "3000000"),
        ("300만원 정도", "3000000"),
        ("삼천만원", "30000000"),
        ("오백만", "5000000"),
        ("250", "250"),
    ],
)
def test_amounts_are_read_as_people_type_them(text, won):
    assert _won(text) == won


def test_values_no_number_or_date_can_be_are_dropped_not_an_error():
    assert normalize_value(FACTS["deposit"], "²") is None
    assert normalize_value(FACTS["deposit"], "9" * 5000) is None
    assert normalize_value(FACTS["deposit"], "많이") is None
    assert normalize_value(FACTS["start_date"], "9999-12-01") is None
    assert normalize_value(FACTS["start_date"], "2026-07-01") == "2026-07-01"


def test_a_case_cannot_carry_a_question_longer_than_a_message_may_be():
    case = {"issue": "dismissal", "question": "해" * (MAX_QUESTION_CHARS + 1), "rounds": 1}
    assert Case.from_dict(case) is None
    assert Case.from_dict({**case, "question": "해고됐어요"}) is not None


def test_a_rule_check_reply_of_the_wrong_shape_is_no_contradiction():
    facts = [f"{RULE_PREFIX}해고 예고는 4명 이하 사업장에도 적용됩니다."]
    for reply in ('{"contradicted": null}', '{"contradicted": 1}', "[1]", '{"contradicted": [true, "1", 7]}'):
        assert contradicted_rules("답변", facts, FakeClaude(other=reply), "model") == [], reply
    assert contradicted_rules("답변", facts, FakeClaude(other='{"contradicted": [1]}'), "model") == [facts[0].removeprefix(RULE_PREFIX)]


def test_a_loan_past_its_ten_years_is_told_so_before_the_steps():
    old = make_plan("money_claim", {"due_date": "2015-01-01", "has_proof": "네"}, today="2026-11-10")
    assert any("이미 지났습니다" in line and "법률 상담" in line for line in old.diagnosis)
    recent = make_plan("money_claim", {"due_date": "2024-01-01", "has_proof": "네"}, today="2026-11-10")
    assert not any("이미 지났습니다" in line for line in recent.diagnosis)


def test_a_deadline_written_another_way_stays_in_the_summary():
    answer = "구제신청은 2027-01-16까지 해야 합니다. 통지는 2026.10.16에 받았습니다."
    reply = "한 줄 요약: 2027년 1월 16일까지 구제신청을 해야 해요.\n- 통지는 2026년 10월 16일에 받았어요."
    result = summarize(FakeClaude(other=reply), "model", answer)
    assert result["dropped"] == 0 and "2027년 1월 16일" in result["summary"]
    added = summarize(FakeClaude(other="한 줄 요약: 2027년 3월 2일까지예요."), "model", answer)
    assert added["dropped"] == 1


def test_phone_card_and_named_account_forms_are_hidden_and_amounts_stay():
    assert mask("010.1234.5678, 02)123-4567, 0212345678") == "[전화번호], [전화번호], [전화번호]"
    assert mask("계좌 110123456789로 보내세요") == "계좌 [계좌번호]로 보내세요"
    assert mask("카드 1234 5678 9012 3456") == "카드 [카드번호]"
    kept = "보증금 1200000000원, 2026-10-16, 2026.10.16, 제3조의2, 0.5퍼센트"
    assert mask(kept) == kept


class _BrokenSearch:
    client = None

    def query(self, *args, **kwargs):
        raise ConnectionError("qdrant is down")


def test_a_failure_that_is_not_a_models_is_a_503_with_an_audit_row(tmp_path, monkeypatch):
    audit = AuditLog(tmp_path / "audit.sqlite3")
    monkeypatch.setattr(main, "_services", lambda: (main.get_settings(), _BrokenSearch(), audit))
    monkeypatch.delenv("QUERY_RATE_LIMIT_PER_MINUTE", raising=False)
    main._rate_limiter.cache_clear()
    response = TestClient(main.app, raise_server_exceptions=False).post("/query", json={"question": "해고 예고 기간은?"})
    assert response.status_code == 503 and response.json() == {"detail": "Answer service unavailable"}
    assert [event["status"] for event in audit.recent(5)] == ["FAILED"]


def test_a_non_ascii_admin_key_is_refused_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "secret")
    monkeypatch.setattr(main, "_audit", lambda: AuditLog(tmp_path / "audit.sqlite3"))
    client = TestClient(main.app, raise_server_exceptions=False)
    assert client.get("/admin/audit", headers={"X-Admin-API-Key": "비밀".encode()}).status_code == 401
    assert client.get("/admin/audit", headers={"X-Admin-API-Key": "secret"}).status_code == 200


def test_too_many_picked_answers_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "_services", lambda: (_ for _ in ()).throw(AssertionError("not reached")))
    main._rate_limiter.cache_clear()
    answers = {f"fact{i}": "네" for i in range(100)}
    response = TestClient(main.app).post("/case", json={"message": "해고됐어요", "answers": answers})
    assert response.status_code == 422


def test_text_model_calls_have_a_timeout(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_WORKSPACE_ID", raising=False)
    client = llm.make_client("test-key")
    assert client.timeout == llm.TIMEOUT_SECONDS
