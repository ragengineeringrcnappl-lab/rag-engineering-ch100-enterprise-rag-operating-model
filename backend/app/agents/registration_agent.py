"""Domain registration checks (PRD section 5, item 2). Pydantic checks types and lengths; this module
checks the platform's own rules: cost-centre format, the models the platform supports and the thresholds.
"""

from __future__ import annotations

from typing import Any

ALLOWED_MODELS = {"local-hash-1536", "text-embedding-3-large"}
KNOWN_THRESHOLDS = {"hit_rate_min", "refusal_accuracy_min"}


def validate_registration(body: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not str(body.get("cost_centre", "")).startswith("CC-"):
        errors.append("cost_centre must start with CC-")
    if body.get("embedding_model") not in ALLOWED_MODELS:
        errors.append(f"embedding_model must be one of {sorted(ALLOWED_MODELS)}")
    thresholds = body.get("eval_thresholds") or {}
    unknown = set(thresholds) - KNOWN_THRESHOLDS
    if unknown:
        errors.append(f"unknown eval thresholds: {sorted(unknown)}")
    for key, value in thresholds.items():
        if key in KNOWN_THRESHOLDS and not (0.0 <= float(value) <= 1.0):
            errors.append(f"{key} must be between 0 and 1")
    if body.get("business_owner") == body.get("data_steward"):
        errors.append("business owner and data steward must be different people (A and R are separate rows in the RACI)")
    return errors
