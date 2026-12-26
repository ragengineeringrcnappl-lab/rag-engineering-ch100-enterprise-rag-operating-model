"""Query log: one row per request in data.query_log. It feeds the SLO report and cost allocation.
It holds no question text. Retirement exports the aggregate and then deletes the rows."""

from __future__ import annotations


class QueryLog:
    def __init__(self, pool):
        self.pool = pool

    def insert(self, row: dict) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                """INSERT INTO data.query_log
                   (request_id, domain_id, subject_id, allowed, reason_code, latency_ms, input_tokens,
                    output_tokens, cost_usd, groundedness, cache_hit)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (row["request_id"], row["domain_id"], row["subject_id"], row["allowed"], row["reason_code"],
                 row["latency_ms"], row["input_tokens"], row["output_tokens"], row["cost_usd"],
                 row["groundedness"], row["cache_hit"]),
            )

    def rows(self, domain_id: str) -> list[dict]:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT request_id, allowed, reason_code, latency_ms, cost_usd, groundedness, cache_hit, created_at "
                "FROM data.query_log WHERE domain_id = %s ORDER BY id",
                (domain_id,),
            ).fetchall()

    def aggregate_all(self) -> dict[str, dict]:
        with self.pool.connection() as conn:
            rows = conn.execute(
                """SELECT domain_id, count(*) AS queries, COALESCE(sum(cost_usd), 0) AS query_cost_usd
                   FROM data.query_log GROUP BY domain_id"""
            ).fetchall()
        return {r["domain_id"]: {"queries": int(r["queries"]), "query_cost_usd": float(r["query_cost_usd"])} for r in rows}
