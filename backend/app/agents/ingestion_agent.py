"""Ingestion validation (data plane). Every document must name a source that is registered in the control
plane for this domain. The classification comes from the registry, never from the document.

The control plane's registry is fetched over an internal, service-authenticated call (see
app/data_plane/control_plane_client.py), so a caller cannot make up its own source list.
"""

from __future__ import annotations

from typing import Any


def validate_documents(docs: list[dict[str, Any]], registry: list[dict[str, Any]], domain_id: str) -> tuple[list[dict[str, Any]], list[str]]:
    by_id = {s["source_id"]: s for s in registry}
    accepted: list[dict[str, Any]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for doc in docs:
        doc_id = doc["doc_id"]
        if doc_id in seen:
            errors.append(f"{doc_id}: duplicate doc_id in this upload")
            continue
        seen.add(doc_id)
        source = by_id.get(doc["source_id"])
        if source is None:
            errors.append(f"{doc_id}: source '{doc['source_id']}' is not registered")
            continue
        if source["domain_id"] != domain_id:
            errors.append(f"{doc_id}: source '{doc['source_id']}' belongs to domain '{source['domain_id']}', not '{domain_id}'")
            continue
        if source.get("status", "active") != "active":
            errors.append(f"{doc_id}: source '{doc['source_id']}' is not active")
            continue
        accepted.append({**doc, "classification": source["classification"]})
    return accepted, errors
