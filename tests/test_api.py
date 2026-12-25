import json

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from legal_agentic_rag import main
from legal_agentic_rag.audit import AuditLog
from legal_agentic_rag.case import Case


class Orchestrator:
    client = None

    def __init__(self):
        self.questions = []

    def query(self, question, top_k, facts=None, articles=None, home=None):
        self.questions.append(question)
        return {
            "status": "ANSWERED",
            "trust": {"trust_score": 0.8},
            "trajectory": [],
            "answer": "답변",
        }

    def query_events(self, question, top_k, facts=None, articles=None, home=None):
        yield "result", self.query(question, top_k, facts, articles)


@pytest.fixture
def api(tmp_path, monkeypatch):
    orchestrator = Orchestrator()
    audit = AuditLog(tmp_path / "audit.sqlite3")
    monkeypatch.setattr(main, "_services", lambda: (main.get_settings(), orchestrator, audit))
    monkeypatch.setattr(main, "_audit", lambda: audit)
    monkeypatch.delenv("QUERY_RATE_LIMIT_PER_MINUTE", raising=False)
    main._rate_limiter.cache_clear()
    yield TestClient(main.app), orchestrator
    main._rate_limiter.cache_clear()


def test_query_records_an_audit_id(api):
    client, _ = api
    response = client.post("/query", json={"question": "해고 예고 기간은?"})
    assert response.status_code == 200
    assert response.json()["audit_id"]


@pytest.mark.parametrize(
    "case",
    [
        None,
        {"issue": "dismissal", "question": "", "rounds": 1},  # no question to answer
        {"issue": "no-such-issue", "question": "해고"},
        {"issue": "dismissal", "question": "해고", "answered": True},
    ],
)
@pytest.mark.parametrize("path", ["/case", "/case/stream"])
def test_a_case_turn_without_an_open_case_needs_a_message(api, case, path):
    client, orchestrator = api
    response = client.post(path, json={"message": "", "case": case, "skip": True})
    assert response.status_code == 422
    assert orchestrator.questions == []


def test_a_case_sent_back_with_bad_fields_is_read_safely_not_a_server_error(api):
    client, orchestrator = api
    case = {"issue": "dismissal", "question": "사장님이 나오지 말래요", "rounds": "abc",
            "facts": ["not", "a", "dict"], "asked": [{"x": 1}, "start_date"], "answered": "yes"}
    response = client.post("/case", json={"message": "", "case": case, "skip": True})
    assert response.status_code == 200
    assert response.json()["action"] == "answer"
    assert orchestrator.questions == ["사장님이 나오지 말래요"]


def test_case_from_dict_checks_every_field():
    assert Case.from_dict("not a dict") is None
    assert Case.from_dict({"issue": "dismissal", "question": 3}) is None
    case = Case.from_dict({"issue": "dismissal", "question": "해고", "rounds": -2, "facts": {"start_date": "2026-01-02", 5: "x"}})
    assert (case.rounds, case.facts, case.asked, case.answered) == (0, {"start_date": "2026-01-02"}, [], False)


def test_questions_over_the_rate_limit_get_429(api, monkeypatch):
    client, orchestrator = api
    monkeypatch.setenv("QUERY_RATE_LIMIT_PER_MINUTE", "2")
    main._rate_limiter.cache_clear()
    codes = [client.post("/query", json={"question": "해고 예고 기간은?"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert len(orchestrator.questions) == 2


def test_the_case_stream_shares_the_rate_limit(api, monkeypatch):
    client, _ = api
    monkeypatch.setenv("QUERY_RATE_LIMIT_PER_MINUTE", "1")
    main._rate_limiter.cache_clear()
    assert client.post("/query", json={"question": "해고 예고 기간은?"}).status_code == 200
    response = client.post("/case/stream", json={"message": "사장님이 나오지 말래요"})
    assert response.status_code == 429


def test_query_and_case_turns_carry_emergency_contacts(api):
    client, _ = api
    assert client.post("/query", json={"question": "해고 예고 기간은?"}).json()["crisis"] == []
    result = client.post("/query", json={"question": "남편이 때려서 집을 나왔어요"}).json()
    assert result["crisis"][0]["id"] == "domestic_violence"
    reply = client.post("/case", json={"message": "스토킹을 당하고 있어요"}).json()
    assert reply["crisis"][0]["id"] == "sexual_violence_stalking"
    stream = client.post("/case/stream", json={"message": "스토킹을 당하고 있어요"}).text
    first = next(line for line in stream.splitlines() if line.startswith("data: "))
    assert '"sexual_violence_stalking"' in first


def test_feedback_cases_export_rated_answers_without_personal_numbers(api, monkeypatch):
    client, _ = api
    monkeypatch.setenv("ADMIN_API_KEY", "secret")
    assert client.get("/admin/feedback-cases.jsonl").status_code == 401
    rated = client.post("/query", json={"question": "010-1234-5678로 해고 문자를 받았어요"}).json()["audit_id"]
    client.post("/query", json={"question": "평가하지 않은 질문"})
    client.post("/feedback", json={"audit_id": rated, "rating": "good"})
    client.post("/feedback", json={"audit_id": rated, "rating": "bad", "reason": "기한이 틀려요"})
    response = client.get("/admin/feedback-cases.jsonl", headers={"X-Admin-API-Key": "secret"})
    assert response.status_code == 200
    lines = [json.loads(line) for line in response.text.splitlines()]
    assert [(line["question"], line["rating"], line["reason"]) for line in lines] == [
        ("[전화번호]로 해고 문자를 받았어요", "bad", "기한이 틀려요")
    ]


def test_admin_endpoints_need_the_configured_key(api, monkeypatch):
    client, _ = api
    monkeypatch.setenv("ADMIN_API_KEY", "")
    assert client.get("/admin/audit").status_code == 503
    monkeypatch.setenv("ADMIN_API_KEY", "secret")
    assert client.get("/admin/audit", headers={"X-Admin-API-Key": "wrong"}).status_code == 401
    assert client.get("/admin/audit", headers={"X-Admin-API-Key": "secret"}).status_code == 200


def test_feedback_on_an_unknown_answer_is_404(api):
    client, _ = api
    assert client.post("/feedback", json={"audit_id": "nope", "rating": "good"}).status_code == 404


def test_services_report_a_missing_openai_key_as_503(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    main._services.cache_clear()
    with pytest.raises(HTTPException) as error:
        main._services()
    assert error.value.status_code == 503


def test_warm_up_searches_each_source_group_and_survives_missing_services(monkeypatch):
    searched = []

    class Store:
        def search_by_vector(self, vector, top_k, authority_types=None):
            searched.append((len(vector), top_k, authority_types))
            return []

    orchestrator = Orchestrator()
    orchestrator.vector_store = Store()
    monkeypatch.setattr(main, "_services", lambda: (main.get_settings(), orchestrator, None))
    main.warm_up()
    assert [types for _, _, types in searched] == [("statute",), ("precedent",), ("administrative_rule",), ("ordinance",)]
    assert all(size == main.WARM_UP_DIMENSIONS and k == 3 for size, k, _ in searched)

    def broken():
        raise HTTPException(status_code=503, detail="no key")

    monkeypatch.setattr(main, "_services", broken)
    main.warm_up()  # logged, not raised


def test_summarize_reads_the_answer_with_the_chat_model(api, monkeypatch):
    client, _ = api
    seen = {}

    def fake(claude, model, answer, question=""):
        seen.update(answer=answer, question=question)
        return {"summary": "한 줄 요약: 요약", "dropped": 0}

    monkeypatch.setattr(main, "summarize", fake)
    response = client.post("/summarize", json={"answer": "긴 답변입니다.", "question": "질문"})
    assert response.status_code == 200
    assert response.json()["summary"] == "한 줄 요약: 요약"
    assert seen == {"answer": "긴 답변입니다.", "question": "질문"}


def test_document_templates_and_drafts(api):
    client, _ = api
    templates = client.get("/documents/templates").json()["templates"]
    assert "criminal_complaint" in {template["id"] for template in templates}
    response = client.post("/documents/draft", json={"template": "loan_letter", "fields": {"claim_amount": "500000"}})
    assert response.status_code == 200
    assert "500,000원" in response.json()["document"]["body"]
    assert client.post("/documents/draft", json={"template": "nope", "fields": {}}).status_code == 404
    assert client.post("/documents/draft", json={"template": "loan_letter", "fields": {"due_date": "어제"}}).status_code == 422


def test_errors_name_the_missing_file_not_the_server_folder(tmp_path):
    from dataclasses import replace

    settings = replace(main.get_settings(), chunk_store_path=tmp_path / "private" / "chunks.sqlite3")
    detail = main._vector_index_status(settings)["detail"]
    assert "chunks.sqlite3" in detail and str(tmp_path) not in detail
