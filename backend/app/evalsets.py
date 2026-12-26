"""Evaluation sets and the evaluation bots. Each domain has its own set (PRD section 4 and section 12):
answerable questions with the source that must be cited, unanswerable questions that must be refused,
and restricted-source questions asked at the public classification.

The bots are synthetic identities that hold reader rights to one domain only, so the cross-domain
probes in an evaluation run go through the same decision path as a real user.
"""

from __future__ import annotations

import json
from pathlib import Path

EVAL_BOTS = {
    "store_ops": "eval-store-ops-bot",
    "supply_chain": "eval-supply-chain-bot",
    "hr": "eval-hr-bot",
}


def load_eval_sets(fixtures_dir: str) -> dict[str, dict]:
    raw = json.loads((Path(fixtures_dir) / "eval_sets.json").read_text(encoding="utf-8"))
    return {k: v for k, v in raw.items() if not k.startswith("_")}
