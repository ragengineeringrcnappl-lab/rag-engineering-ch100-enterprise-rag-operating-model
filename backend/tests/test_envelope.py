import pytest

from app.models import SignedDecision
from app.security.envelope import EnvelopeError, sign_decision, verify_envelope

from tests.helpers import KEY, NOW, decision


def test_signed_decision_verifies_before_expiry():
    envelope = sign_decision(decision(), KEY)
    assert verify_envelope(envelope, KEY, NOW + 10).domain_id == "store_ops"


def test_changed_domain_breaks_the_signature():
    envelope = sign_decision(decision(), KEY)
    tampered = SignedDecision(decision=decision(domain_id="hr"), kid=envelope.kid, signature=envelope.signature)
    with pytest.raises(EnvelopeError, match="signature mismatch"):
        verify_envelope(tampered, KEY, NOW)


def test_wrong_key_is_rejected_without_leaking_it():
    envelope = sign_decision(decision(), KEY)
    with pytest.raises(EnvelopeError) as info:
        verify_envelope(envelope, "a-different-key-0123456789abcdef", NOW)
    assert KEY not in str(info.value)


def test_expired_envelope_is_rejected():
    envelope = sign_decision(decision(), KEY)
    with pytest.raises(EnvelopeError, match="expired"):
        verify_envelope(envelope, KEY, NOW + 300)


def test_unknown_algorithm_or_key_id_is_rejected():
    envelope = sign_decision(decision(), KEY)
    with pytest.raises(EnvelopeError):
        verify_envelope(SignedDecision(decision=envelope.decision, alg="none", kid=envelope.kid,
                                       signature=envelope.signature), KEY, NOW)
    with pytest.raises(EnvelopeError):
        verify_envelope(SignedDecision(decision=envelope.decision, alg=envelope.alg, kid="other",
                                       signature=envelope.signature), KEY, NOW)
