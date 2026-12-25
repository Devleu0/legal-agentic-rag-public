import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from legal_agentic_rag import main


class FakeOrchestrator:
    client = None

    def query_events(self, question, top_k, facts, articles, home=None):
        yield "stage", "retrieve"
        yield "stage", "answer"
        yield "result", {"status": "ANSWERED", "answer": "답", "trust": {"trust_score": 0.9}, "trajectory": []}


class FakeAudit:
    def record(self, **kwargs):
        return "audit-1"


def _events(text):
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_the_plan_comes_first_then_steps_then_the_result(monkeypatch):
    monkeypatch.setattr(main, "_services", lambda: (SimpleNamespace(chat_model="m"), FakeOrchestrator(), FakeAudit()))
    monkeypatch.setattr(main, "extract_facts", lambda *args: ({}, None))
    client = TestClient(main.app)
    case = {"issue": "dismissal", "question": "해고됐어요", "facts": {"workplace_size": "5명 이상"}, "rounds": 1}
    response = client.post("/case/stream", json={"message": "", "case": case, "skip": True})
    events = _events(response.text)
    assert [name for name, _ in events] == ["plan", "stage", "stage", "result"]
    assert events[0][1]["plan"]["steps"] and events[0][1]["case"]["answered"]
    assert events[-1][1]["audit_id"] == "audit-1"


def test_a_case_that_needs_facts_streams_the_questions(monkeypatch):
    monkeypatch.setattr(main, "_services", lambda: (SimpleNamespace(chat_model="m"), FakeOrchestrator(), FakeAudit()))
    monkeypatch.setattr(main, "extract_facts", lambda *args: ({}, None))
    events = _events(TestClient(main.app).post("/case/stream", json={"message": "사장님이 해고하래요"}).text)
    assert events[0][0] == "ask" and events[0][1]["questions"]


class BrokenOrchestrator(FakeOrchestrator):
    def query_events(self, question, top_k, facts, articles, home=None):
        yield "stage", "retrieve"
        raise KeyError("assessment")


def test_an_error_mid_answer_ends_the_stream_with_an_error_event(monkeypatch):
    monkeypatch.setattr(main, "_services", lambda: (SimpleNamespace(chat_model="m"), BrokenOrchestrator(), FakeAudit()))
    monkeypatch.setattr(main, "extract_facts", lambda *args: ({}, None))
    case = {"issue": "dismissal", "question": "해고됐어요", "facts": {"workplace_size": "5명 이상"}, "rounds": 1}
    events = _events(TestClient(main.app).post("/case/stream", json={"message": "", "case": case, "skip": True}).text)
    assert [name for name, _ in events] == ["plan", "stage", "error"]
