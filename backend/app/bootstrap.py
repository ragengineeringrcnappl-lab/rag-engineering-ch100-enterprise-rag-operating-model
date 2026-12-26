"""One-shot onboarding (compose service `bootstrap`). It drives the three product domains and the loyalty
pilot through the same public API a team would use: register, fit assessment, discovery, onboarding,
sources, grants, ingestion, pilot, evaluation, release gates, RACI approvals, production.

Idempotent: a domain already in production or pilot is left alone, and a retired domain is terminal and skipped.
A release that fails its gates stops
the run with a non-zero exit code and prints the failed gates.

Usage: python -m app.bootstrap   (needs CONTROL_PLANE_URL, DATA_PLANE_URL, FIXTURES_DIR)
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import httpx

CONTROL = os.getenv("CONTROL_PLANE_URL", "http://localhost:8001")
DATA = os.getenv("DATA_PLANE_URL", "http://localhost:8000")
FIXTURES = Path(os.getenv("FIXTURES_DIR", "/app/data/fixtures"))


def log(message: str) -> None:
    print(f"[bootstrap] {message}", flush=True)


def wait_for(url: str, attempts: int = 60) -> None:
    for attempt in range(1, attempts + 1):
        try:
            if httpx.get(f"{url}/health", timeout=3).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise SystemExit(f"service at {url} did not become healthy")


def login(user_id: str) -> str:
    response = httpx.post(f"{CONTROL}/v1/auth/login", json={"user_id": user_id}, timeout=10)
    response.raise_for_status()
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def call(method: str, url: str, token: str, body: dict | None = None, ok: tuple[int, ...] = (200, 201)) -> dict:
    response = httpx.request(method, url, headers=auth(token), json=body, timeout=60)
    if response.status_code not in ok:
        raise SystemExit(f"{method} {url} -> {response.status_code}: {response.text[:400]}")
    return response.json() if response.content else {}


def domain_state(domain_id: str, token: str) -> dict | None:
    response = httpx.get(f"{CONTROL}/v1/domains/{domain_id}", headers=auth(token), timeout=10)
    return response.json() if response.status_code == 200 else None


def main() -> None:
    wait_for(CONTROL)
    wait_for(DATA)
    identities = json.loads((FIXTURES / "identities.json").read_text(encoding="utf-8"))["identities"]
    domains = json.loads((FIXTURES / "domains.json").read_text(encoding="utf-8"))["domains"]
    role_holder: dict[str, str] = {}
    for ident in identities:
        for role in ident["roles"]:
            role_holder.setdefault(role, ident["user_id"])

    platform = login("plat-kim")
    steward_tokens: dict[str, str] = {}
    summary = []

    for spec in domains:
        d = spec["domain_id"]
        existing = domain_state(d, platform)
        if existing and existing["lifecycle_state"] == "retired":
            log(f"{d}: retired (terminal), skipping")
            summary.append({"domain_id": d, "state": "retired", "action": "skipped"})
            continue
        if existing and (existing["lifecycle_state"] == "production"
                         or (existing["lifecycle_state"] == "pilot" and spec["target_state"] == "pilot")):
            log(f"{d}: already {existing['lifecycle_state']}, skipping")
            summary.append({"domain_id": d, "state": existing["lifecycle_state"], "action": "skipped"})
            continue

        if existing is None:
            body = {k: spec[k] for k in ("domain_id", "name", "business_case", "business_owner", "technical_owner",
                                         "data_steward", "risk_tier", "cohort_size", "cost_centre",
                                         "monthly_budget_usd", "embedding_model", "eval_thresholds")}
            created = call("POST", f"{CONTROL}/v1/domains", platform, body)
            log(f"{d}: registered, fit assessment -> {created['fit_assessment']['service_tier']}")
        state = domain_state(d, platform)["lifecycle_state"]
        if state == "proposal":
            call("POST", f"{CONTROL}/v1/domains/{d}/lifecycle", platform, {"to_state": "discovery", "reason": "fit assessment done"})
            state = "discovery"
        if state == "discovery":
            call("POST", f"{CONTROL}/v1/domains/{d}/lifecycle", platform, {"to_state": "onboarding", "reason": "onboarding started"})

        steward = login(role_holder[f"data_steward:{d}"])
        steward_tokens[d] = steward
        for source in spec["sources"]:
            response = httpx.post(f"{CONTROL}/v1/domains/{d}/sources", headers=auth(steward), json=source, timeout=20)
            if response.status_code not in (201, 409):
                raise SystemExit(f"source {source['source_id']}: {response.status_code} {response.text[:300]}")
        log(f"{d}: {len(spec['sources'])} sources registered with owners")

        for ident in identities:
            for role in ident["roles"]:
                if role == f"reader:{d}":
                    call("POST", f"{CONTROL}/v1/domains/{d}/grants", platform,
                         {"subject_id": ident["user_id"], "role": "reader"}, ok=(200, 201))
        log(f"{d}: reader grants recorded for entitled subjects")

        ingest = call("POST", f"{DATA}/v1/domains/{d}/ingest", steward)
        log(f"{d}: ingested {ingest['documents_ingested']} documents, {ingest['chunks_written']} chunks, "
            f"corpus {ingest['corpus_version']}")

        if domain_state(d, platform)["lifecycle_state"] == "onboarding":
            call("POST", f"{CONTROL}/v1/domains/{d}/lifecycle", platform,
                 {"to_state": "pilot", "reason": "sources registered and documents ingested"})
        if spec["target_state"] != "production":
            summary.append({"domain_id": d, "state": "pilot", "action": "onboarded"})
            continue

        eval_token = login("eval-lead")
        run = call("POST", f"{DATA}/v1/domains/{d}/evaluations", eval_token)
        log(f"{d}: evaluation {run['run_id']}: hit {run['hit_rate']:.2f}, refusals {run['refusal_accuracy']:.2f}, "
            f"groundedness {run['groundedness']:.2f}, p95 {run['p95_latency_ms']:.0f} ms, "
            f"cross-domain denied {run['cross_domain_denied']}/{run['cross_domain_probes']}")

        release = {
            "product_version": "1.0.0", "corpus_version": ingest["corpus_version"],
            "index_version": ingest["index_version"], "evaluation_run_id": run["run_id"],
            "cost_review": {"estimated_monthly_usd": spec["estimated_monthly_usd"], "reviewed_by": "Diego Alvarez"},
            "on_call_owner": spec["on_call_owner"], "dashboards_url": spec["dashboards_url"],
            "rollback_plan": spec["rollback_plan"],
        }
        rel = call("POST", f"{CONTROL}/v1/domains/{d}/releases", steward_tokens[d], release)
        if rel["status"] != "gates_passed":
            failed = [g for g in rel["gate_results"] if not g["passed"]]
            for g in failed:
                log(f"{d}: GATE FAILED {g['gate']}: {g['detail']}")
            raise SystemExit(1)
        log(f"{d}: release {rel['release_id']} passed all gates; approvals required: {rel['required_approvals']}")

        for role in rel["required_approvals"]:
            approver = role_holder[role]
            call("POST", f"{CONTROL}/v1/releases/{rel['release_id']}/approvals", login(approver), {"note": "bootstrap"})
            log(f"{d}: approved by {role} ({approver})")
        final = domain_state(d, platform)
        log(f"{d}: now {final['lifecycle_state']}, index {final['index_version']}")
        summary.append({"domain_id": d, "state": final["lifecycle_state"], "action": "released"})

    log("summary " + json.dumps(summary))


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPError as exc:
        print(f"[bootstrap] HTTP error: {exc}", file=sys.stderr)
        raise SystemExit(1)
