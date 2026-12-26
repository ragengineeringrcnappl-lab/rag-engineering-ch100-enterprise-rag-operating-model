"""Identity node and the graph's denial path, run on the real node functions with fake dependencies."""

import asyncio

from app.agents import identity_agent
from app.security.tokens import issue_token

SECRET = "unit-test-identity-secret-0123456789"


class Deps:
    class settings:  # noqa: N801 - a stand-in for the Settings object
        identity_secret = SECRET


def test_identity_node_accepts_a_valid_token_and_sets_claims():
    token = issue_token({"sub": "store-lee", "roles": ["reader:store_ops"]}, SECRET, 60)
    out = asyncio.run(identity_agent.run({"token": token}, Deps))
    assert out["allowed"] is True and out["claims"]["sub"] == "store-lee"


def test_identity_node_refuses_a_bad_token_with_unauthenticated():
    out = asyncio.run(identity_agent.run({"token": "bad.token"}, Deps))
    assert out["allowed"] is False and out["reason_code"] == "UNAUTHENTICATED"
