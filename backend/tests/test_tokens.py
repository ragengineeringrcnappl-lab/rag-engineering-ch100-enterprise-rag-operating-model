import pytest

from app.security.tokens import TokenError, issue_token, verify_token

SECRET = "unit-test-identity-secret-0123456789"


def test_roundtrip_returns_claims_with_roles():
    token = issue_token({"sub": "store-lee", "roles": ["reader:store_ops"]}, SECRET, 60, now=1000)
    claims = verify_token(token, SECRET, now=1010)
    assert claims["sub"] == "store-lee"
    assert claims["roles"] == ["reader:store_ops"]


def test_tampered_payload_is_rejected():
    token = issue_token({"sub": "guest-visitor", "roles": []}, SECRET, 60, now=1000)
    payload, signature = token.split(".")
    forged = issue_token({"sub": "store-lee", "roles": ["reader:hr"]}, "another-secret-value-0123456789abcd", 60, now=1000)
    with pytest.raises(TokenError):
        verify_token(forged, SECRET, now=1010)
    with pytest.raises(TokenError):
        verify_token(f"{payload}.{signature[:-2]}AA", SECRET, now=1010)


def test_expired_token_is_rejected_at_the_boundary():
    token = issue_token({"sub": "store-lee", "roles": []}, SECRET, 60, now=1000)
    verify_token(token, SECRET, now=1059)
    with pytest.raises(TokenError, match="expired"):
        verify_token(token, SECRET, now=1060)


def test_malformed_token_is_rejected():
    with pytest.raises(TokenError):
        verify_token("not-a-token", SECRET)
