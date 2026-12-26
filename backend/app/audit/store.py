"""Append-only audit trail. The database trigger in db/schema.sql rejects UPDATE and DELETE.

Audit rows never contain question text, only a SHA-256 of it, so the trail cannot leak restricted content.
"""

from __future__ import annotations

import hashlib

from psycopg.types.json import Jsonb


class AuditStore:
    def __init__(self, pool):
        self.pool = pool

    def record(
        self,
        *,
        request_id: str,
        service_identity: str,
        action: str,
        resource: str,
        decision: str,
        domain_id: str | None = None,
        subject_id: str | None = None,
        reason_code: str | None = None,
        policy_version: str | None = None,
        question: str | None = None,
        detail: dict | None = None,
    ) -> None:
        question_hash = hashlib.sha256(question.encode("utf-8")).hexdigest() if question else None
        with self.pool.connection() as conn:
            conn.execute(
                """INSERT INTO audit.events
                   (request_id, service_identity, domain_id, subject_id, action, resource, decision,
                    reason_code, policy_version, question_sha256, detail)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (request_id, service_identity, domain_id, subject_id, action, resource, decision,
                 reason_code, policy_version, question_hash, Jsonb(detail or {})),
            )

    def list_events(self, limit: int = 100, domain_id: str | None = None) -> list[dict]:
        with self.pool.connection() as conn:
            if domain_id:
                rows = conn.execute(
                    "SELECT * FROM audit.events WHERE domain_id = %s ORDER BY id DESC LIMIT %s", (domain_id, limit)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM audit.events ORDER BY id DESC LIMIT %s", (limit,)).fetchall()
        for row in rows:
            row["event_time"] = row["event_time"].isoformat()
        return rows
