"""Data-plane enforcement: a decision is used only if it is genuine, current, for this subject, this domain,
this classification and the model the domain was indexed with."""

import pytest

from app.agents.enforcement_agent import EnforcementError, enforce
from app.models import SignedDecision
from app.security.envelope import sign_decision

from tests.helpers import KEY, NOW, decision


def run(envelope, **overrides):
    args = {"signing_key": KEY, "subject_id": "store-lee", "domain_id": "store_ops",
            "classification": "public", "serving_model": "local-hash-1536", "now": NOW}
    args.update(overrides)
    return enforce(envelope, **args)


def test_valid_decision_passes():
    assert run(sign_decision(decision(), KEY)).domain_id == "store_ops"


def test_decision_for_another_domain_is_refused():
    with pytest.raises(EnforcementError) as info:
        run(sign_decision(decision(), KEY), domain_id="hr")
    assert info.value.reason_code == "CROSS_DOMAIN_DENIED"


def test_decision_issued_to_another_person_is_a_replay():
    with pytest.raises(EnforcementError) as info:
        run(sign_decision(decision(), KEY), subject_id="sam-other")
    assert info.value.reason_code == "REPLAYED_DECISION"


def test_forged_envelope_is_invalid():
    env = sign_decision(decision(), KEY)
    forged = SignedDecision(decision=decision(allowed_classifications=["public", "restricted"]),
                            kid=env.kid, signature=env.signature)
    with pytest.raises(EnforcementError) as info:
        run(forged)
    assert info.value.reason_code == "ENVELOPE_INVALID"


def test_expired_envelope_is_refused():
    with pytest.raises(EnforcementError) as info:
        run(sign_decision(decision(), KEY), now=NOW + 301)
    assert info.value.reason_code == "DECISION_EXPIRED"


def test_denied_decision_surfaces_its_reason():
    with pytest.raises(EnforcementError) as info:
        run(sign_decision(decision(allow=False, reason_code="NOT_ENTITLED"), KEY))
    assert info.value.reason_code == "NOT_ENTITLED"


def test_classification_outside_the_decision_is_refused():
    with pytest.raises(EnforcementError) as info:
        run(sign_decision(decision(), KEY), classification="restricted")
    assert info.value.reason_code == "CLASSIFICATION_NOT_PERMITTED"


def test_model_index_drift_is_refused():
    with pytest.raises(EnforcementError) as info:
        run(sign_decision(decision(embedding_model="text-embedding-3-large"), KEY), serving_model="local-hash-1536")
    assert info.value.reason_code == "MODEL_INDEX_DRIFT"
