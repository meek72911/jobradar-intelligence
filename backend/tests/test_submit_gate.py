"""Submit-route gate tests: unapproved apps must 403 without touching a browser."""

from fastapi.testclient import TestClient

import app.routes.submit as mod
from app.main import app


class Q:
    def __init__(self, data=None):
        self._data = data

    def select(self, *a):
        return self

    def eq(self, *a):
        return self

    def single(self):
        return self

    def limit(self, *a):
        return self

    def execute(self):
        return self

    @property
    def data(self):
        return self._data

    def insert(self, row):
        self._row = row
        return self

    def update(self, row):
        return self


class FakeSB:
    def __init__(self, application):
        self.application = application
        self.inserted = []

    def table(self, name):
        if name == "applications":
            return Q(self.application)
        if name == "receipts":
            q = Q([{"id": "r1"}])

            def ins(row):
                self.inserted.append(row)
                return Q([{"id": "r1"}])

            q.insert = ins
            return q
        return Q([])


def client_with(application):
    mod.supabase = lambda: FakeSB(application)
    return TestClient(app, raise_server_exceptions=False)


AUTH = {"Authorization": "Bearer dev:u"}


def test_unapproved_submit_403():
    c = client_with(
        {
            "id": "a1",
            "approval_state": "pending",
            "user_id": "u",
            "posting_id": "p",
            "intended_answers_json": {},
            "postings": {"url": "https://x", "companies": {"ats_type": "greenhouse"}},
        }
    )
    r = c.post("/applications/a1/submit", json={}, headers=AUTH)
    assert r.status_code == 403


def test_missing_application_404():
    c = client_with(None)
    assert c.post("/applications/nope/submit", json={}, headers=AUTH).status_code == 404


def test_unknown_ats_400_without_browser():
    c = client_with(
        {
            "id": "a1",
            "approval_state": "approved",
            "user_id": "u",
            "posting_id": "p",
            "intended_answers_json": {},
            "postings": {
                "url": "https://x",
                "companies": {"ats_type": "carrier-pigeon"},
            },
        }
    )
    assert c.post("/applications/a1/submit", json={}, headers=AUTH).status_code == 400


def test_no_token_401():
    c = client_with(
        {
            "id": "a1",
            "approval_state": "approved",
            "user_id": "u",
            "posting_id": "p",
            "intended_answers_json": {},
            "postings": {"url": "https://x", "companies": {"ats_type": "greenhouse"}},
        }
    )
    assert c.post("/applications/a1/submit", json={}).status_code == 401


def test_wrong_user_403():
    c = client_with(
        {
            "id": "a1",
            "approval_state": "approved",
            "user_id": "u",
            "posting_id": "p",
            "intended_answers_json": {},
            "postings": {"url": "https://x", "companies": {"ats_type": "greenhouse"}},
        }
    )
    r = c.post(
        "/applications/a1/submit",
        json={},
        headers={"Authorization": "Bearer dev:intruder"},
    )
    assert r.status_code == 403
