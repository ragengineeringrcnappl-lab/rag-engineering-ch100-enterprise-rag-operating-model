"""Citation verifier node (data plane). Measures groundedness: the share of cited sentences whose
content words are supported by the passage they cite. A sentence needs at least half its content
words in the cited passage to count as grounded.
"""

from __future__ import annotations

import re

_WORD = re.compile(r"[a-z0-9]+")
_CITE = re.compile(r"\[(\d+)\]")
STOPWORDS = {"the", "and", "for", "are", "with", "from", "that", "this", "must", "can", "you", "your", "not", "has", "have"}


_CLAIM = re.compile(r"([^\[\]]+?)\s*\[(\d+)\]")


def groundedness(answer: str | None, passages: list[dict]) -> float | None:
    """Each claim is the text before a [n] marker. It is grounded when at least half of its content words
    appear in passage n. No claim at all (no citations) scores 0.0; a refusal has no groundedness."""
    if not answer:
        return None
    claims = 0
    grounded = 0
    for text, number in _CLAIM.findall(answer):
        n = int(number)
        words = {w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in STOPWORDS}
        if not words:
            continue
        claims += 1
        if 1 <= n <= len(passages):
            support = set(_WORD.findall(passages[n - 1]["content"].lower()))
            if len(words & support) / len(words) >= 0.5:
                grounded += 1
    return round(grounded / claims, 4) if claims else 0.0


async def run(state: dict, deps) -> dict:
    return {"groundedness": groundedness(state.get("answer"), state.get("passages", []))}
