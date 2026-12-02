"""Lane A: auth unit tests + RLS policy static audit + live adversarial tests (skipped w/o env)."""

import json
import os

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.exceptions import HTTPException

from app.core import auth, config
from app.core.auth import current_user_id, require_user


def test_dev_token_accepted():
    assert current_user_id("Bearer dev:alice") == "alice"


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("supabase_url", "https://proj.supabase.co"),
        ("supabase_service_key", "test-service-key"),
        ("supabase_jwt_secret", "test-legacy-secret"),
    ],
)
def test_dev_token_rejected_if_any_supabase_auth_setting_is_configured(
    monkeypatch, setting, value
):
    monkeypatch.setattr(config.settings, setting, value)
    with pytest.raises(HTTPException) as error:
        current_user_id("Bearer dev:alice")
    assert error.value.status_code == 401


def test_missing_token_401():
    with pytest.raises(HTTPException) as e:
        current_user_id(None)
    assert e.value.status_code == 401


def test_garbage_token_401():
    with pytest.raises(HTTPException) as e:
        current_user_id("Bearer nope")
    assert e.value.status_code == 401


def test_require_user_match():
    assert require_user("u", "u") == "u"


def test_require_user_mismatch_403():
    with pytest.raises(HTTPException) as e:
        require_user("u", "intruder")
    assert e.value.status_code == 403


def test_jwt_verified_when_secret_set(monkeypatch):
    monkeypatch.setattr(
        config.settings, "supabase_jwt_secret", "s3cret-test-secret-32bytes-min!!"
    )
    monkeypatch.setattr(config.settings, "supabase_url", "https://proj.supabase.co")
    token = pyjwt.encode(
        {"sub": "jwt-user", "iss": "https://proj.supabase.co/auth/v1"},
        "s3cret-test-secret-32bytes-min!!",
        algorithm="HS256",
    )
    assert current_user_id(f"Bearer {token}") == "jwt-user"
    with pytest.raises(HTTPException):
        current_user_id("Bearer dev:jwt-user")  # dev bypass dead when secret set


def test_jwt_rejects_foreign_issuer(monkeypatch):
    monkeypatch.setattr(
        config.settings, "supabase_jwt_secret", "s3cret-test-secret-32bytes-min!!"
    )
    monkeypatch.setattr(config.settings, "supabase_url", "https://proj.supabase.co")
    token = pyjwt.encode(
        {"sub": "jwt-user", "iss": "https://evil.supabase.co/auth/v1"},
        "s3cret-test-secret-32bytes-min!!",
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as e:
        current_user_id(f"Bearer {token}")
    assert e.value.status_code == 401


def test_es256_jwks_verified_without_legacy_secret(monkeypatch):
    project_url = "https://jwks-test.supabase.co"
    issuer = f"{project_url}/auth/v1"
    monkeypatch.setattr(config.settings, "supabase_url", f"{project_url}/")
    monkeypatch.setattr(config.settings, "supabase_jwt_secret", "")
    monkeypatch.setattr(auth, "_jwks_client", auth._jwks_client.__wrapped__)
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_jwk = json.loads(
        pyjwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key())
    )
    public_jwk.update(kid="test-signing-key", alg="ES256", use="sig")

    def fetch_jwks(client):
        assert client.uri == f"{issuer}/.well-known/jwks.json"
        return {"keys": [public_jwk]}

    monkeypatch.setattr(pyjwt.PyJWKClient, "fetch_data", fetch_jwks)
    for token_issuer in (issuer, "https://other.supabase.co/auth/v1"):
        token = pyjwt.encode(
            {"sub": "alice", "iss": token_issuer},
            private_key,
            algorithm="ES256",
            headers={"kid": "test-signing-key"},
        )
        if token_issuer == issuer:
            assert current_user_id(f"Bearer {token}") == "alice"
        else:
            with pytest.raises(HTTPException) as error:
                current_user_id(f"Bearer {token}")
            assert error.value.status_code == 401


PER_USER_TABLES = [
    "profiles",
    "resumes",
    "matches",
    "applications",
    "receipts",
    "ats_credentials",
    "status_updates",
    "referral_drafts",
    "company_watchlists",
    "council_sessions",
    "evidence_records",
    "workflow_runs",
    "application_events",
    "candidate_claims",
    "policy_decisions",
    "tool_calls",
]
# council votes/reviews/verdicts inherit ownership via session join:
RELATED_TABLES = ["council_votes", "council_reviews", "council_verdicts"]

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


def _read(rel: str) -> str:
    with open(os.path.join(ROOT, *rel.split("/"))) as f:
        return f.read()


def test_policies_cover_all_per_user_tables():
    sql = _read("supabase/policies.sql")
    for t in PER_USER_TABLES:
        assert f"on {t}" in sql, f"missing RLS policy for {t}"
        assert "auth.uid() = user_id" in sql
    for t in RELATED_TABLES:
        assert f"on {t}" in sql, f"missing RLS policy for {t}"
        assert "select user_id from council_sessions" in sql


def test_invites_locked_down():
    sql = _read("supabase/policies.sql")
    assert "alter table invites enable row level security" in sql.lower()
    code = _no_comments(sql).lower()
    assert "on invites" not in code


def _no_comments(sql: str) -> str:
    return "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))


def test_migrations_scope_user_id_correctly():
    shared = _read("supabase/migrations/001_shared.sql")
    peruser = _read("supabase/migrations/002_per_user.sql")
    intel = _read("supabase/migrations/005_discovery_intel.sql")
    graph = _read("supabase/migrations/009_graph_foundation.sql")
    assert "user_id" not in _no_comments(shared)
    for t in PER_USER_TABLES:
        assert t in peruser or t in intel or t in graph, (
            f"{t} missing from per-user migrations"
        )
    for t in ["source_registry", "posting_sources", "discovery_runs", "hiring_signals"]:
        assert t in intel
    # watch/skip triage states exist
    assert "'watch'" in _read("supabase/migrations/006_match_decisions.sql")


LIVE = bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_ANON_KEY"))


@pytest.mark.skipif(not LIVE, reason="needs live Supabase anon key")
def test_live_cross_user_read_denied():
    """Adversarial: anon client for user A must not read user B rows. Requires two test JWTs."""
    assert False, "run manually with USER_A_JWT/USER_B_JWT"


def test_single_or_none_maps_empty_to_none():
    from app.core.supabase import single_or_none

    class EmptyError(Exception):
        pass

    class Q:
        def single(self):
            return self

        def execute(self):
            raise EmptyError("PGRST116 zero rows")

    assert single_or_none(Q()) is None
