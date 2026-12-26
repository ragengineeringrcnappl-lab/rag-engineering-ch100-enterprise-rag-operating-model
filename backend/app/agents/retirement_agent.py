"""Retirement with deletion evidence (PRD section 5, item 10; section 10 acceptance).

Order of the workflow (control plane orchestrates, data plane executes its part):
  1. request and approvals (domain owner, platform owner, data steward; see raci_agent.py)
  2. export the required records to a signed JSON bundle (sources, releases, lifecycle, grants, query
     aggregates, evaluation runs, document manifest). Chunk text stays in the source system.
  3. revoke every active grant, so entitlement is gone before any data is removed
  4. purge the data plane: chunks, document rows, answer cache, query log (after export)
  5. verify counts are zero and write the evidence record; mark the domain retired
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.agents.raci_agent import missing_approvals


def retirement_checklist(*, lifecycle_state: str, required: list[str], approvals: list[str]) -> list[dict[str, Any]]:
    missing = missing_approvals(required, approvals)
    serving_or_paused = lifecycle_state in {"pilot", "production", "change", "suspended"}
    return [
        {"step": "state_allows_retirement", "passed": serving_or_paused,
         "detail": f"current state {lifecycle_state}"},
        {"step": "approvals_recorded", "passed": not missing,
         "detail": "all required approvals recorded" if not missing else f"missing {missing}"},
    ]


def export_bundle(*, domain: dict[str, Any], sources: list[dict[str, Any]], releases: list[dict[str, Any]],
                  lifecycle: list[dict[str, Any]], grants: list[dict[str, Any]], data_export: dict[str, Any]) -> bytes:
    body = {
        "schema": "retail-rag-retirement-export/v1",
        "domain": domain,
        "sources": sources,
        "releases": releases,
        "lifecycle_events": lifecycle,
        "grants": grants,
        "data_plane": data_export,
    }
    return json.dumps(body, sort_keys=True, indent=2, default=str).encode("utf-8")


def sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def build_evidence(*, domain_id: str, before: dict[str, int], after: dict[str, int], grants_revoked: int,
                   grants_active_after: int, export_path: str, export_sha256: str, executed_by: str,
                   started_at: str, completed_at: str, approvals: list[str]) -> dict[str, Any]:
    purged = {k: before[k] - after.get(k, 0) for k in before}
    checks = {
        "chunks_deleted": after.get("chunks", 0) == 0,
        "documents_deleted": after.get("documents", 0) == 0,
        "answer_cache_deleted": after.get("answer_cache", 0) == 0,
        "query_log_deleted": after.get("query_log", 0) == 0,
        "grants_revoked": grants_active_after == 0,
        "export_written": bool(export_sha256) and bool(export_path),
    }
    return {
        "domain_id": domain_id,
        "executed_by": executed_by,
        "started_at": started_at,
        "completed_at": completed_at,
        "approvals": approvals,
        "counts_before": before,
        "counts_after": after,
        "purged": purged,
        "grants_revoked": grants_revoked,
        "export_path": export_path,
        "export_sha256": export_sha256,
        "checks": checks,
        "verified": all(checks.values()),
    }
