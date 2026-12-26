"""Synthetic demo identities (no passwords). Production replaces this with Microsoft Entra ID (OIDC)."""

from __future__ import annotations

import json
from pathlib import Path


def load_identities(path: str) -> dict[str, dict]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return {item["user_id"]: item for item in raw["identities"]}
