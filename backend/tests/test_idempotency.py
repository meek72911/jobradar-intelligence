"""Idempotency slice: second submit returns duplicate without redispatch."""

import os

from fastapi.testclient import TestClient

import app.routes.submit as submit_mod
from app.main import app
from tests.support import MiniDB

AUTH = {"Authorization": "Bearer dev:u"}


def _approved_app():
    return {
        "id": "a1",
        "approval_state": "approved",
        "user_id": "u",
        "posting_id": "p",
        "intended_answers_json": {},
        "postings": {"url": "https://x", "companies": {"ats_type": "greenhouse"}},
    }


def _ok_receipt():
    return {
        "id": "r1",
        "user_id": "u",
        "application_id": "a1",
        "method": "playwright",
        "fields_json": {"ats": "greenhouse", "ok": True},
        "attempt_logs_json": [],
    }


def _client_with_db(db):
    submit_mod.supabase = lambda: db
    return TestClient(app, raise_server_exceptions=False)


def test_second_submit_returns_duplicate_without_dispatch(monkeypatch):
    db = MiniDB(seed={"applications": [_approved_app()], "receipts": [_ok_receipt()]})

    async def _boom(*a, **k):
        raise AssertionError("dispatch must not be called on duplicate")

    monkeypatch.setattr(submit_mod, "dispatch_submit", _boom)
    c = _client_with_db(db)
    r = c.post("/applications/a1/submit", json={}, headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body.get("duplicate") is True
    assert body.get("ok") is True
    assert body["receipt"]["id"] == "r1"
    assert body.get("attempts") == []


def test_unapproved_still_403_despite_receipt():
    pending = dict(_approved_app())
    pending["approval_state"] = "pending"
    db = MiniDB(seed={"applications": [pending], "receipts": [_ok_receipt()]})
    c = _client_with_db(db)
    r = c.post("/applications/a1/submit", json={}, headers=AUTH)
    assert r.status_code == 403


def test_cross_user_still_403_despite_receipt():
    db = MiniDB(seed={"applications": [_approved_app()], "receipts": [_ok_receipt()]})
    c = _client_with_db(db)
    r = c.post(
        "/applications/a1/submit",
        json={},
        headers={"Authorization": "Bearer dev:intruder"},
    )
    assert r.status_code == 403


def _read_policies():
    root = os.path.join(os.path.dirname(__file__), "..", "..")
    with open(os.path.join(root, "supabase", "policies.sql")) as f:
        return f.read()


def test_invites_rls_enabled_zero_policies():
    sql = _read_policies()
    lowered = sql.lower()
    assert "alter table invites enable row level security" in lowered
    code_lines = [
        line for line in sql.splitlines() if not line.strip().startswith("--")
    ]
    for line in code_lines:
        low = line.lower()
        assert not ("create policy" in low and "on invites" in low), (
            f"invites must have zero policies: {line}"
        )
    assert "on invites" not in "\n".join(code_lines).lower()


TRIGGER_ROUTES = [
    "/sourcing/run",
    "/discovery/run/greenhouse",
    "/discovery/run/lever",
    "/discovery/run/ashby",
    "/discovery/run/workday",
    "/discovery/harvest-forms",
]


def test_trigger_routes_require_auth():
    c = TestClient(app, raise_server_exceptions=False)
    for path in TRIGGER_ROUTES:
        r = c.post(path, json={})
        assert r.status_code == 401, f"{path} must 401 without token"
