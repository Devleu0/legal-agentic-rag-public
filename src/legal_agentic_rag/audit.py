import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


# How often record() deletes expired events when a retention period is set.
PURGE_EVERY = timedelta(hours=1)


class AuditLog:
    def __init__(self, path: Path, retention_days: int = 0):
        """retention_days > 0 deletes events (and their feedback) older than that:
        questions about a person's own case can hold personal details."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.retention_days = retention_days
        self._last_purge: datetime | None = None
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    question TEXT NOT NULL,
                    status TEXT NOT NULL,
                    trust_score REAL NOT NULL,
                    trajectory_json TEXT NOT NULL,
                    response_json TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS feedback (
                    id TEXT PRIMARY KEY,
                    audit_id TEXT NOT NULL REFERENCES audit_events (id),
                    created_at TEXT NOT NULL,
                    rating TEXT NOT NULL,
                    reason TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS audit_events_created_at ON audit_events (created_at)"
            )
        if retention_days > 0:
            self.purge()

    def purge(self, now: datetime | None = None) -> int:
        """Delete events older than the retention period; the number deleted."""
        if self.retention_days <= 0:
            return 0
        now = now or datetime.now(timezone.utc)
        cutoff = (now - timedelta(days=self.retention_days)).isoformat()
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM feedback WHERE audit_id IN"
                " (SELECT id FROM audit_events WHERE created_at < ?)",
                (cutoff,),
            )
            deleted = connection.execute(
                "DELETE FROM audit_events WHERE created_at < ?", (cutoff,)
            ).rowcount
        self._last_purge = now
        return deleted

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def record(
        self,
        question: str,
        status: str,
        trust_score: float,
        trajectory: list[dict[str, Any]],
        response: dict[str, Any],
    ) -> str:
        event_id = str(uuid4())
        if self.retention_days > 0 and (
            self._last_purge is None or datetime.now(timezone.utc) - self._last_purge >= PURGE_EVERY
        ):
            self.purge()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO audit_events
                    (id, created_at, question, status, trust_score,
                     trajectory_json, response_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    datetime.now(timezone.utc).isoformat(),
                    question,
                    status,
                    trust_score,
                    json.dumps(trajectory, ensure_ascii=False),
                    json.dumps(response, ensure_ascii=False),
                ),
            )
        return event_id

    def record_feedback(self, audit_id: str, rating: str, reason: str = "") -> str | None:
        """Attach a user's rating to an answer; None when the answer is unknown."""
        feedback_id = str(uuid4())
        with self._connect() as connection:
            if not connection.execute(
                "SELECT 1 FROM audit_events WHERE id = ?", (audit_id,)
            ).fetchone():
                return None
            connection.execute(
                "INSERT INTO feedback (id, audit_id, created_at, rating, reason)"
                " VALUES (?, ?, ?, ?, ?)",
                (feedback_id, audit_id, datetime.now(timezone.utc).isoformat(), rating, reason),
            )
        return feedback_id

    def rated(self, limit: int = 1000) -> list[dict[str, Any]]:
        """Answers people rated, newest first, each with its latest rating."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT e.id, e.created_at, e.question, e.status, e.trust_score, f.rating, f.reason
                FROM audit_events e
                JOIN feedback f ON f.audit_id = e.id
                WHERE f.created_at = (SELECT MAX(created_at) FROM feedback WHERE audit_id = e.id)
                GROUP BY e.id
                ORDER BY e.created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, created_at, question, status, trust_score,
                       trajectory_json, response_json
                FROM audit_events
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            feedback: dict[str, list[dict[str, Any]]] = {}
            ids = [row["id"] for row in rows]
            if ids:
                for item in connection.execute(
                    "SELECT audit_id, created_at, rating, reason FROM feedback"
                    " WHERE audit_id IN (" + ",".join("?" * len(ids)) + ") ORDER BY created_at",
                    ids,
                ):
                    feedback.setdefault(item["audit_id"], []).append(
                        {"created_at": item["created_at"], "rating": item["rating"], "reason": item["reason"]}
                    )
        return [
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "question": row["question"],
                "status": row["status"],
                "trust_score": row["trust_score"],
                "trajectory": json.loads(row["trajectory_json"]),
                "response": json.loads(row["response_json"]),
                "feedback": feedback.get(row["id"], []),
            }
            for row in rows
        ]

