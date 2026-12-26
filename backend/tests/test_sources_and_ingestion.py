"""Source registration (PRD item 3) and the data plane's registry check on ingestion."""

from datetime import date

from app.agents.ingestion_agent import validate_documents
from app.agents.source_steward_agent import validate_source, with_freshness

TODAY = date(2026, 12, 26)
SOURCE = {"source_id": "sop-returns", "title": "Store Returns", "authoritative_owner": "Dana Harris",
          "classification": "internal", "refresh_slo_days": 90, "last_updated": "2026-11-20",
          "retention_policy": "3 years", "deletion_contract": "remove within 24 hours",
          "access_scope": ["reader:store_ops"]}


def test_valid_source_has_no_errors():
    assert validate_source(SOURCE, domain_id="store_ops", today=TODAY) == []


def test_team_name_is_not_an_accountable_owner():
    errors = validate_source({**SOURCE, "authoritative_owner": "Store Operations Team"}, domain_id="store_ops", today=TODAY)
    assert any("named person" in e for e in errors)


def test_single_word_owner_is_rejected():
    assert validate_source({**SOURCE, "authoritative_owner": "Dana"}, domain_id="store_ops", today=TODAY)


def test_access_scope_granting_another_domain_is_rejected():
    errors = validate_source({**SOURCE, "access_scope": ["reader:store_ops", "reader:hr"]},
                             domain_id="store_ops", today=TODAY)
    assert errors == ["access_scope grants another domain: reader:hr"]


def test_access_scope_with_unknown_role_is_rejected():
    errors = validate_source({**SOURCE, "access_scope": ["everyone"]}, domain_id="store_ops", today=TODAY)
    assert any("not a reader or clearance role" in e for e in errors)


def test_future_or_malformed_update_date_is_rejected():
    assert validate_source({**SOURCE, "last_updated": "2027-01-01"}, domain_id="store_ops", today=TODAY)
    assert validate_source({**SOURCE, "last_updated": "26/12/2026"}, domain_id="store_ops", today=TODAY)


def test_freshness_follows_the_refresh_slo_boundary():
    assert with_freshness({**SOURCE, "last_updated": date(2026, 9, 27), "refresh_slo_days": 90}, TODAY)["freshness"] == "fresh"
    assert with_freshness({**SOURCE, "last_updated": date(2026, 9, 26), "refresh_slo_days": 90}, TODAY)["freshness"] == "stale"


REGISTRY = [
    {"source_id": "sop-returns", "domain_id": "store_ops", "classification": "internal", "status": "active"},
    {"source_id": "hr-pay", "domain_id": "hr", "classification": "restricted", "status": "active"},
    {"source_id": "old-src", "domain_id": "store_ops", "classification": "public", "status": "retired"},
]


def doc(doc_id, source_id, text="Returns need a receipt or a store credit."):
    return {"doc_id": doc_id, "source_id": source_id, "title": "t", "text": text}


def test_registered_documents_take_classification_from_the_registry():
    accepted, errors = validate_documents([doc("a", "sop-returns")], REGISTRY, "store_ops")
    assert errors == [] and accepted[0]["classification"] == "internal"


def test_unregistered_source_is_rejected():
    accepted, errors = validate_documents([doc("a", "made-up")], REGISTRY, "store_ops")
    assert accepted == [] and "not registered" in errors[0]


def test_document_citing_another_domains_source_is_rejected():
    accepted, errors = validate_documents([doc("a", "hr-pay")], REGISTRY, "store_ops")
    assert accepted == [] and "belongs to domain 'hr'" in errors[0]


def test_inactive_source_is_rejected():
    _, errors = validate_documents([doc("a", "old-src")], REGISTRY, "store_ops")
    assert "not active" in errors[0]


def test_duplicate_doc_id_in_one_upload_is_rejected():
    accepted, errors = validate_documents([doc("a", "sop-returns"), doc("a", "sop-returns")], REGISTRY, "store_ops")
    assert len(accepted) == 1 and "duplicate" in errors[0]
