"""내 문서로 묻기 (D-68): reading a photo or scan, the document in the answer prompt and the
number check, and what the audit log may hold (length and file count, never the text)."""

import base64
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from legal_agentic_rag import main, upload
from legal_agentic_rag.audit import AuditLog
from legal_agentic_rag.answer_writer import write_checked
from legal_agentic_rag.graph import KnowledgeGraph
from legal_agentic_rag.prompts import answer_prompt
from tests.claude_fake import FakeClaude

PNG = base64.b64encode(b"\x89PNG fake image bytes").decode()
SECRET = "홍길동 010-1234-5678 주민번호 900101-1234567 계좌 110-123-456789"
DOCUMENT = f"해고통지서\n귀하를 2026-12-31자로 해고합니다. 해고예고수당 3,200,000원. {SECRET}"


class Orchestrator:
    client = None

    def __init__(self):
        self.documents = []

    def query(self, question, top_k, facts=None, articles=None, home=None, document=None):
        self.documents.append(document)
        return {
            "status": "ANSWERED",
            "trust": {"trust_score": 0.8},
            "trajectory": [],
            "answer": f"통지서에 {document[:10] if document else ''}라고 적혀 있습니다.",
        }

    def query_events(self, question, top_k, facts=None, articles=None, home=None, document=None):
        yield "result", self.query(question, top_k, facts, articles, home, document)


@pytest.fixture
def api(tmp_path, monkeypatch):
    orchestrator = Orchestrator()
    audit = AuditLog(tmp_path / "audit.sqlite3")
    monkeypatch.setattr(main, "_services", lambda: (main.get_settings(), orchestrator, audit))
    monkeypatch.setattr(main, "_audit", lambda: audit)
    monkeypatch.delenv("QUERY_RATE_LIMIT_PER_MINUTE", raising=False)
    main._rate_limiter.cache_clear()
    yield TestClient(main.app), orchestrator, tmp_path / "audit.sqlite3"
    main._rate_limiter.cache_clear()


def audit_dump(path) -> str:
    with sqlite3.connect(path) as connection:
        return json.dumps(connection.execute("SELECT * FROM audit_events").fetchall(), ensure_ascii=False)


@pytest.fixture
def reader(monkeypatch):
    client = FakeClaude(other="계약서\n임대인 전화 010-9999-8888\n보증금 5,000만원")
    monkeypatch.setattr(main, "_claude", lambda: client)
    monkeypatch.setattr(main, "_audit", lambda: pytest.fail("the document is not kept"))
    monkeypatch.setattr(main, "_services", lambda: pytest.fail("reading needs no search"))
    monkeypatch.delenv("QUERY_RATE_LIMIT_PER_MINUTE", raising=False)
    main._rate_limiter.cache_clear()
    return TestClient(main.app), client


def test_read_sends_images_to_claude_and_masks_the_text(reader):
    api, client = reader
    response = api.post("/document/read", json={"images": [{"media_type": "image/png", "data": PNG}]})
    assert response.status_code == 200
    assert response.json() == {"text": "계약서\n임대인 전화 [전화번호]\n보증금 5,000만원", "truncated": False}
    (call,) = client.calls
    block = call["messages"][0]["content"][0]
    assert block["type"] == "image" and block["source"] == {"type": "base64", "media_type": "image/png", "data": PNG}
    assert "그대로" in call["system"]


def test_read_orders_pages_and_caps_the_text(reader):
    api, client = reader
    client.other = "가" * 20000
    pages = [{"media_type": "image/jpeg", "data": PNG}] * 2
    body = api.post("/document/read", json={"images": pages}).json()
    assert len(body["text"]) == upload.MAX_DOCUMENT_CHARS and body["truncated"] is True


@pytest.mark.parametrize(
    "images",
    [
        [],
        [{"media_type": "image/png", "data": PNG}] * (upload.MAX_IMAGES + 1),
        [{"media_type": "application/pdf", "data": PNG}],
        [{"media_type": "image/png", "data": "이건 base64가 아님!!"}],
        [{"media_type": "image/png", "data": base64.b64encode(b"x" * (upload.MAX_IMAGE_BYTES + 1)).decode()}],
    ],
)
def test_read_refuses_bad_images_without_calling_the_model(reader, images):
    api, client = reader
    assert api.post("/document/read", json={"images": images}).status_code == 422
    assert client.calls == []


def test_read_is_rate_limited(reader, monkeypatch):
    api, _ = reader
    monkeypatch.setenv("QUERY_RATE_LIMIT_PER_MINUTE", "1")
    main._rate_limiter.cache_clear()
    body = {"images": [{"media_type": "image/png", "data": PNG}]}
    assert api.post("/document/read", json=body).status_code == 200
    assert api.post("/document/read", json=body).status_code == 429
    main._rate_limiter.cache_clear()


def test_lease_is_recognised_by_its_words():
    assert upload.looks_like_lease("임대인과 임차인은 보증금 5천만원으로 계약한다")
    assert not upload.looks_like_lease(DOCUMENT)


def test_a_question_with_a_document_masks_it_and_records_only_its_size(api):
    client, orchestrator, path = api
    body = client.post("/query", json={"question": "이 해고 정당한가요?", "document": DOCUMENT, "document_files": 2}).json()
    (sent,) = orchestrator.documents
    assert "[전화번호]" in sent and "[주민등록번호]" in sent and "[계좌번호]" in sent
    assert "010-1234-5678" not in sent and "900101" not in sent
    assert body["document"] == {"chars": len(sent), "files": 2, "lease": False}
    dump = audit_dump(path)
    assert "이 해고 정당한가요?" in dump
    assert "해고통지서" not in dump and "3,200,000" not in dump and "홍길동" not in dump
    assert f'chars\\": {len(sent)}' in dump and 'files\\": 2' in dump
    assert "해고예고수당" not in dump  # not even in the stored answer, which may quote the document


def test_a_question_without_a_document_is_as_before(api):
    client, orchestrator, path = api
    body = client.post("/query", json={"question": "해고 예고 기간은?"}).json()
    assert orchestrator.documents == [None] and "document" not in body
    assert "해고 예고 기간은?" in audit_dump(path) and "통지서" in audit_dump(path)


@pytest.mark.parametrize("path_name", ["/case", "/case/stream"])
def test_a_case_turn_passes_the_document_and_keeps_it_out_of_the_audit_log(api, path_name):
    client, orchestrator, path = api
    case = {"issue": "dismissal", "question": "해고당했어요", "rounds": 1}
    response = client.post(path_name, json={"message": "해고당했어요", "case": case, "skip": True, "document": DOCUMENT})
    assert response.status_code == 200
    assert orchestrator.documents and "[전화번호]" in orchestrator.documents[0]
    dump = audit_dump(path)
    assert "해고통지서" not in dump and "3,200,000" not in dump


def test_the_failure_path_records_length_only(tmp_path, monkeypatch):
    class Failing(Orchestrator):
        def query(self, *args, **kwargs):
            raise RuntimeError(f"boom {kwargs['document']}")

    audit = AuditLog(tmp_path / "audit.sqlite3")
    monkeypatch.setattr(main, "_services", lambda: (main.get_settings(), Failing(), audit))
    client = TestClient(main.app)
    assert client.post("/query", json={"question": "이 해고 정당한가요?", "document": DOCUMENT}).status_code == 503
    dump = audit_dump(tmp_path / "audit.sqlite3")
    assert "FAILED" in dump and "document_attached" in dump
    assert "해고통지서" not in dump and "boom" not in dump


def test_the_answer_prompt_marks_the_document_as_facts_not_sources():
    prompt = answer_prompt("해고 정당한가요?", [], document="귀하를 해고합니다.")
    assert "법적 근거 아님" in prompt and "귀하를 해고합니다." in prompt
    assert prompt.index("귀하를 해고합니다.") < prompt.index("근거:\n")
    assert "법적 근거 아님" not in answer_prompt("해고 정당한가요?", [])


class _Graph(KnowledgeGraph):
    def __init__(self):
        pass


def test_dates_and_amounts_from_the_document_pass_the_number_check_as_facts():
    answer = "통지서에는 2026-12-31자 해고와 3,200,000원이 적혀 있고, 2027-05-05까지 신청하세요."
    checked = write_checked(
        lambda *_: answer, "해고 정당한가요?", [], [], _Graph(), lambda _: [], "model", document=DOCUMENT
    )
    # The document's date and amount are accepted; a date it does not have is still flagged.
    assert checked.number_check.unverified == ["2027-05-05"]
    without = write_checked(lambda *_: answer, "해고 정당한가요?", [], [], _Graph(), lambda _: [], "model")
    assert "2026-12-31" in without.number_check.unverified and "3,200,000원" in without.number_check.unverified
