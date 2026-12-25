from pathlib import Path

from legal_agentic_rag.audit import AuditLog


def test_audit_log_records_and_returns_query_trajectory(tmp_path: Path):
    audit = AuditLog(tmp_path / "audit.sqlite3")
    event_id = audit.record(
        question="예시 질의",
        status="REJECTED",
        trust_score=0.2,
        trajectory=[{"step": "answer_rejected"}],
        response={"reasons": ["근거 부족"]},
    )

    event = audit.recent(limit=1)[0]

    assert event["id"] == event_id
    assert event["question"] == "예시 질의"
    assert event["trajectory"] == [{"step": "answer_rejected"}]
    assert event["response"]["reasons"] == ["근거 부족"]


def test_feedback_attaches_to_a_recorded_answer_only(tmp_path: Path):
    audit = AuditLog(tmp_path / "audit.sqlite3")
    event_id = audit.record(
        question="해고 예고 기간은?",
        status="ANSWERED",
        trust_score=0.8,
        trajectory=[],
        response={},
    )

    assert audit.record_feedback(event_id, "bad", "근거가 틀렸어요") is not None
    assert audit.record_feedback("no-such-answer", "good") is None
    assert [
        (item["rating"], item["reason"]) for item in audit.recent(limit=1)[0]["feedback"]
    ] == [("bad", "근거가 틀렸어요")]


def test_retention_deletes_old_events_and_their_feedback(tmp_path: Path):
    from datetime import datetime, timedelta, timezone

    audit = AuditLog(tmp_path / "audit.sqlite3", retention_days=30)
    old = audit.record(question="오래된 질문", status="ANSWERED", trust_score=0.8, trajectory=[], response={})
    audit.record_feedback(old, "good")
    new = audit.record(question="새 질문", status="ANSWERED", trust_score=0.8, trajectory=[], response={})
    with audit._connect() as connection:
        connection.execute(
            "UPDATE audit_events SET created_at = ? WHERE id = ?",
            ((datetime.now(timezone.utc) - timedelta(days=31)).isoformat(), old),
        )

    assert audit.purge() == 1
    assert [event["id"] for event in audit.recent()] == [new]
    with audit._connect() as connection:
        assert connection.execute("SELECT count(*) FROM feedback").fetchone()[0] == 0


def test_without_retention_nothing_is_deleted(tmp_path: Path):
    audit = AuditLog(tmp_path / "audit.sqlite3")
    audit.record(question="질문", status="ANSWERED", trust_score=0.8, trajectory=[], response={})
    assert audit.purge() == 0
    assert len(audit.recent()) == 1
