from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routes import product
from tests.support import MiniDB

PATH = "/applications/a1/outcome"
OWNER = {"Authorization": "Bearer dev:u"}


@pytest.fixture
def tracker(monkeypatch):
    db = MiniDB(
        {
            "applications": [
                {
                    "id": "a1",
                    "user_id": "u",
                    "approval_state": "approved",
                    "outcome": None,
                }
            ],
            "receipts": [{"application_id": "a1", "user_id": "u", "method": "manual"}],
        }
    )
    monkeypatch.setattr(product, "supabase", lambda: db)
    return TestClient(app, raise_server_exceptions=False), db


def test_owner_can_record_and_correct_each_outcome(tracker):
    client, db = tracker
    receipts = deepcopy(db.tables["receipts"])
    for outcome in ("interviewing", "offer", "rejected", "ghosted", "applied"):
        response = client.patch(PATH, json={"outcome": outcome}, headers=OWNER)
        assert response.status_code == 200
        assert response.json() == {"outcome": outcome}
        assert db.tables["applications"][0]["outcome"] == outcome
    assert db.tables["applications"][0]["approval_state"] == "approved"
    assert db.tables["receipts"] == receipts


def test_owner_can_record_outcome_for_successful_automated_receipt(tracker):
    client, db = tracker
    db.tables["receipts"][0].update(method="playwright", fields_json={"ok": True})
    assert (
        client.patch(PATH, json={"outcome": "offer"}, headers=OWNER).status_code == 200
    )


@pytest.mark.parametrize(
    ("headers", "status"),
    [({}, 401), ({"Authorization": "Bearer dev:other"}, 403)],
)
def test_other_callers_cannot_change_outcome(tracker, headers, status):
    client, db = tracker
    response = client.patch(PATH, json={"outcome": "offer"}, headers=headers)
    assert response.status_code == status
    assert db.tables["applications"][0]["outcome"] is None


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"outcome": None},
        {"outcome": "submitted"},
        {"outcome": "offer", "approval_state": "approved"},
        {"outcome": "offer", "user_id": "other"},
    ],
)
def test_update_accepts_only_a_recognized_outcome(tracker, body):
    client, db = tracker
    assert client.patch(PATH, json=body, headers=OWNER).status_code == 422
    assert db.tables["applications"][0]["outcome"] is None


@pytest.mark.parametrize(
    ("approval", "receipt"),
    [
        ("pending", {"method": "manual"}),
        ("approved", None),
        ("approved", {"method": "playwright", "fields_json": {"ok": False}}),
        ("approved", {"method": "manual", "user_id": "other"}),
    ],
)
def test_outcome_requires_approval_and_successful_owned_receipt(
    tracker, approval, receipt
):
    client, db = tracker
    db.tables["applications"][0]["approval_state"] = approval
    db.tables["receipts"] = (
        [{"application_id": "a1", "user_id": "u", **receipt}] if receipt else []
    )
    response = client.patch(PATH, json={"outcome": "offer"}, headers=OWNER)
    assert response.status_code == 409
    assert db.tables["applications"][0]["outcome"] is None


def test_unknown_application_has_no_outcome(tracker):
    client, _ = tracker
    response = client.patch(
        "/applications/unknown/outcome", json={"outcome": "offer"}, headers=OWNER
    )
    assert response.status_code == 404
