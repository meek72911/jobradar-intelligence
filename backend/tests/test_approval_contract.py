import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routes import applications
from tests.support import MiniDB

APPROVAL = "/approvals/m1/approve"
AUTH = {"Authorization": "Bearer dev:u"}


@pytest.fixture
def approval_client(monkeypatch):
    db = MiniDB(
        seed={
            "matches": [
                {"id": "m1", "user_id": "u", "posting_id": "p1", "status": "pending"}
            ]
        }
    )
    monkeypatch.setattr(applications, "supabase", lambda: db)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, db


def test_dashboard_approval_accepts_json_and_keeps_only_answers(approval_client):
    client, db = approval_client
    answers = {"work_authorization": "India"}
    response = client.post(
        APPROVAL, json={"resume_version": 2, "answers": answers}, headers=AUTH
    )

    assert response.status_code == 200, response.text
    assert response.json()["resume_version"] == 2
    assert response.json()["intended_answers_json"] == answers
    assert db.tables["matches"][0]["status"] == "approved"


def test_legacy_approval_accepts_query_and_flat_answers(approval_client):
    client, _ = approval_client
    answers = {"work_authorization": "India"}
    response = client.post(
        APPROVAL, params={"resume_version": 3}, json=answers, headers=AUTH
    )

    assert response.status_code == 200, response.text
    assert response.json()["resume_version"] == 3
    assert response.json()["intended_answers_json"] == answers


def test_invalid_dashboard_approval_leaves_match_unapproved(approval_client):
    client, db = approval_client
    response = client.post(
        APPROVAL, json={"resume_version": 1, "answers": []}, headers=AUTH
    )

    assert response.status_code == 422
    assert db.tables["matches"][0]["status"] == "pending"
    assert db.tables["applications"] == []


def test_expired_posting_cannot_be_approved(approval_client):
    client, db = approval_client
    db.tables["matches"][0]["postings"] = {"verification": "EXPIRED"}
    response = client.post(
        APPROVAL, json={"resume_version": 1, "answers": {}}, headers=AUTH
    )

    assert response.status_code == 409
    assert db.tables["matches"][0]["status"] == "pending"
    assert db.tables["applications"] == []


def test_manual_receipt_needs_approval_and_is_safe_to_retry(monkeypatch):
    db = MiniDB(
        seed={
            "applications": [
                {
                    "id": "application-1",
                    "user_id": "u",
                    "posting_id": "p",
                    "approval_state": "pending",
                }
            ],
            "matches": [
                {"id": "m", "user_id": "u", "posting_id": "p", "status": "pending"}
            ],
        }
    )
    monkeypatch.setattr(applications, "supabase", lambda: db)
    with TestClient(app) as client:
        path = "/applications/application-1/receipt"
        assert client.post(path, headers=AUTH, json={}).status_code == 403
        assert db.tables["receipts"] == []
        db.tables["applications"][0]["approval_state"] = "approved"
        first = client.post(path, headers=AUTH, json={"note": "manual"})
        second = client.post(path, headers=AUTH, json={"note": "retry"})
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert len(db.tables["receipts"]) == 1
    assert db.tables["matches"][0]["status"] == "applied"
