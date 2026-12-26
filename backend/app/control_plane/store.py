"""Control-plane persistence. Plain SQL, one method per question the API asks. No business rules live here;
the rules are in app/agents/ so they can be unit-tested without a database."""

from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb


class ControlStore:
    def __init__(self, pool):
        self.pool = pool

    # ----- domains -----------------------------------------------------------
    def get_domain(self, domain_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute("SELECT * FROM control.domains WHERE domain_id = %s", (domain_id,)).fetchone()

    def list_domains(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT * FROM control.domains ORDER BY domain_id").fetchall()

    def insert_domain(self, row: dict[str, Any]) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                """INSERT INTO control.domains
                   (domain_id, name, business_case, business_owner, technical_owner, data_steward, risk_tier,
                    service_tier, lifecycle_state, cost_centre, monthly_budget_usd, cohort_size, embedding_model,
                    eval_thresholds)
                   VALUES (%(domain_id)s, %(name)s, %(business_case)s, %(business_owner)s, %(technical_owner)s,
                           %(data_steward)s, %(risk_tier)s, %(service_tier)s, 'proposal', %(cost_centre)s,
                           %(monthly_budget_usd)s, %(cohort_size)s, %(embedding_model)s, %(eval_thresholds)s)""",
                {**row, "eval_thresholds": Jsonb(row.get("eval_thresholds", {}))},
            )

    def set_state(self, domain_id: str, to_state: str, *, actor: str, reason: str, from_state: str | None,
                  extra: dict[str, Any] | None = None) -> None:
        sets = ["lifecycle_state = %s", "updated_at = now()"]
        values: list[Any] = [to_state]
        for key, value in (extra or {}).items():
            sets.append(f"{key} = %s")
            values.append(value)
        if to_state == "retired":
            sets.append("retired_at = now()")
        with self.pool.connection() as conn:
            with conn.transaction():
                conn.execute(f"UPDATE control.domains SET {', '.join(sets)} WHERE domain_id = %s",
                             (*values, domain_id))
                conn.execute(
                    """INSERT INTO control.lifecycle_events (domain_id, from_state, to_state, actor, reason)
                       VALUES (%s, %s, %s, %s, %s)""",
                    (domain_id, from_state, to_state, actor, reason),
                )

    def update_domain(self, domain_id: str, **fields: Any) -> None:
        if not fields:
            return
        sets = ", ".join(f"{k} = %s" for k in fields)
        with self.pool.connection() as conn:
            conn.execute(f"UPDATE control.domains SET {sets}, updated_at = now() WHERE domain_id = %s",
                         (*fields.values(), domain_id))

    def lifecycle_events(self, domain_id: str) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT from_state, to_state, actor, reason, event_time FROM control.lifecycle_events "
                "WHERE domain_id = %s ORDER BY id", (domain_id,)).fetchall()

    # ----- sources -----------------------------------------------------------
    def insert_source(self, domain_id: str, body: dict[str, Any], registered_by: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                """INSERT INTO control.sources
                   (source_id, domain_id, title, authoritative_owner, classification, refresh_slo_days, last_updated,
                    retention_policy, deletion_contract, access_scope, registered_by)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (body["source_id"], domain_id, body["title"], body["authoritative_owner"], body["classification"],
                 body["refresh_slo_days"], body["last_updated"], body["retention_policy"], body["deletion_contract"],
                 body["access_scope"], registered_by),
            )

    def list_sources(self, domain_id: str, status: str | None = None) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            rows = conn.execute(
                """SELECT source_id, domain_id, title, authoritative_owner, classification, refresh_slo_days,
                          last_updated, retention_policy, deletion_contract, access_scope, registered_by
                   FROM control.sources WHERE domain_id = %s ORDER BY source_id""", (domain_id,)).fetchall()
        return rows

    def get_source(self, source_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute("SELECT * FROM control.sources WHERE source_id = %s", (source_id,)).fetchone()

    # ----- grants ---------------------------------------------------------------
    def grant_active(self, subject_id: str, domain_id: str) -> bool:
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM control.grants WHERE subject_id = %s AND domain_id = %s AND revoked_at IS NULL LIMIT 1",
                (subject_id, domain_id)).fetchone()
        return row is not None

    def add_grant(self, subject_id: str, domain_id: str, role: str, granted_by: str) -> bool:
        with self.pool.connection() as conn:
            cur = conn.execute(
                """INSERT INTO control.grants (subject_id, domain_id, role, granted_by)
                   VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (subject_id, domain_id, role, granted_by))
            return cur.rowcount == 1

    def revoke_grants(self, domain_id: str, subject_id: str | None = None) -> int:
        with self.pool.connection() as conn:
            if subject_id:
                cur = conn.execute("UPDATE control.grants SET revoked_at = now() WHERE domain_id = %s AND subject_id = %s AND revoked_at IS NULL",
                                   (domain_id, subject_id))
            else:
                cur = conn.execute("UPDATE control.grants SET revoked_at = now() WHERE domain_id = %s AND revoked_at IS NULL",
                                   (domain_id,))
            return cur.rowcount

    def active_grants(self, domain_id: str) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT subject_id, role, granted_by, granted_at, revoked_at FROM control.grants WHERE domain_id = %s ORDER BY id",
                (domain_id,)).fetchall()

    # ----- releases -------------------------------------------------------------
    def insert_release(self, row: dict[str, Any]) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                """INSERT INTO control.releases
                   (release_id, domain_id, product_version, corpus_version, index_version, evaluation_run_id,
                    evidence, submitted_by, status, gate_results, required_approvals)
                   VALUES (%(release_id)s, %(domain_id)s, %(product_version)s, %(corpus_version)s, %(index_version)s,
                           %(evaluation_run_id)s, %(evidence)s, %(submitted_by)s, %(status)s, %(gate_results)s,
                           %(required_approvals)s)""",
                {**row, "evidence": Jsonb(row["evidence"]), "gate_results": Jsonb(row["gate_results"])},
            )

    def get_release(self, release_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute("SELECT * FROM control.releases WHERE release_id = %s", (release_id,)).fetchone()

    def list_releases(self, domain_id: str) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT * FROM control.releases WHERE domain_id = %s ORDER BY created_at",
                                (domain_id,)).fetchall()

    def update_release(self, release_id: str, **fields: Any) -> None:
        values = {k: (Jsonb(v) if k in ("approvals", "gate_results") else v) for k, v in fields.items()}
        sets = ", ".join(f"{k} = %s" for k in values)
        with self.pool.connection() as conn:
            conn.execute(f"UPDATE control.releases SET {sets} WHERE release_id = %s", (*values.values(), release_id))

    # ----- incidents ------------------------------------------------------------
    def insert_incident(self, row: dict[str, Any]) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                """INSERT INTO control.incidents (incident_id, domain_id, kind, summary, route, reported_by)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (row["incident_id"], row["domain_id"], row["kind"], row["summary"], Jsonb(row["route"]),
                 row["reported_by"]))

    def list_incidents(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT * FROM control.incidents ORDER BY created_at DESC").fetchall()

    # ----- retirements ------------------------------------------------------------
    def get_retirement(self, domain_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute("SELECT * FROM control.retirements WHERE domain_id = %s", (domain_id,)).fetchone()

    def insert_retirement(self, row: dict[str, Any]) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                """INSERT INTO control.retirements (retirement_id, domain_id, status, requested_by, approvals)
                   VALUES (%s, %s, 'requested', %s, '[]'::jsonb)""",
                (row["retirement_id"], row["domain_id"], row["requested_by"]))

    def update_retirement(self, retirement_id: str, **fields: Any) -> None:
        values = {k: (Jsonb(v) if k in ("approvals", "evidence") else v) for k, v in fields.items()}
        sets = ", ".join(f"{k} = %s" for k in values)
        with self.pool.connection() as conn:
            conn.execute(f"UPDATE control.retirements SET {sets} WHERE retirement_id = %s",
                         (*values.values(), retirement_id))

    # ----- shared costs -------------------------------------------------------------
    def seed_shared_costs(self, items: list[dict[str, Any]]) -> None:
        with self.pool.connection() as conn:
            for item in items:
                conn.execute(
                    """INSERT INTO control.shared_platform_costs (item, owner, monthly_usd) VALUES (%s, %s, %s)
                       ON CONFLICT (item) DO UPDATE SET owner = EXCLUDED.owner, monthly_usd = EXCLUDED.monthly_usd""",
                    (item["item"], item["owner"], item["monthly_usd"]))

    def shared_costs(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute("SELECT item, owner, monthly_usd FROM control.shared_platform_costs ORDER BY item").fetchall()
