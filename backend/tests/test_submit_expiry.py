"""Expired listings may be reviewed, but an approved submission cannot dispatch."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routes import runs, submit
from tests.support import MiniDB, MiniQuery

AUTH = {"Authorization": "Bearer dev:owner"}
SUBMIT_PATHS = ["/applications/a1/submit", "/runs/submit/a1"]


@pytest.fixture
def submit_case(monkeypatch):
    db = MiniDB(
        seed={
            "applications": [
                {
                    "id": "a1",
                    "user_id": "owner",
                    "approval_state": "approved",
                    "posting_id": "p1",
                    "postings": {
                        "url": "https://example.org/job",
                        "verification": "EXPIRED",
                        "companies": {"ats_type": "greenhouse"},
                    },
                }
            ]
        }
    )
    monkeypatch.setattr(submit, "supabase", lambda: db)
    monkeypatch.setattr(runs, "supabase", lambda: db)
    selects = []
    select = MiniQuery.select

    def record_select(query, *columns):
        if query.table == "applications":
            selects.append(columns[0])
        return select(query, *columns)

    monkeypatch.setattr(MiniQuery, "select", record_select)
    calls = []

    async def fake_dispatch(ats, job_url, answers, resume_path):
        calls.append((ats, job_url))
        return True, []

    monkeypatch.setattr(submit, "dispatch_submit", fake_dispatch)
    monkeypatch.setattr(runs, "SUBMIT_FN", None)
    app = FastAPI()
    app.include_router(submit.router)
    app.include_router(runs.router)
    with TestClient(app) as client:
        yield client, db, calls, selects


@pytest.mark.parametrize("path", SUBMIT_PATHS)
def test_approved_expired_posting_cannot_dispatch(path, submit_case):
    client, db, calls, selects = submit_case

    response = client.post(path, headers=AUTH)

    assert response.status_code == 409
    assert response.json() == {"detail": "posting expired"}
    assert "verification" in selects[0]
    assert not calls
    assert not db.tables["receipts"]
    assert not db.tables["workflow_runs"]


@pytest.mark.parametrize("path", SUBMIT_PATHS)
def test_expired_posting_keeps_existing_success_receipt(path, submit_case):
    client, db, calls, _ = submit_case
    db.table("receipts").insert(
        {"id": "r1", "user_id": "owner", "application_id": "a1", "ok": True}
    ).execute()

    response = client.post(path, headers=AUTH)

    assert response.status_code == 200
    assert response.json()["duplicate"] is True
    assert response.json()["receipt"]["id"] == "r1"
    assert not calls
    assert len(db.tables["receipts"]) == 1


@pytest.mark.parametrize("path", SUBMIT_PATHS)
def test_approved_open_posting_can_dispatch(path, submit_case):
    client, db, calls, _ = submit_case
    db.tables["applications"][0]["postings"]["verification"] = "VERIFIED"

    response = client.post(path, headers=AUTH)

    assert response.status_code == 200
    assert calls == [("greenhouse", "https://example.org/job")]
    assert len(db.tables["receipts"]) == 1
