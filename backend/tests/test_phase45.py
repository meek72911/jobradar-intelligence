"""Phase 4 + 5 tests. Draft/invite routes run against the same FakeSB harness style."""

import pytest
from fastapi.testclient import TestClient

import app.routes.invites as invites_mod
import app.routes.referral as referral_mod
from app.lib.referral import draft_referral_request, extract_signals
from app.main import app


def test_extract_signals_finds_referral_posts():
    posts = [
        {
            "url": "https://x/1",
            "text": "Happy to refer strong engineers, my team is hiring!",
        },
        {"url": "https://x/2", "text": "Cute cat photos thread"},
    ]
    out = extract_signals(posts)
    assert len(out) == 1 and out[0]["employee_post_url"] == "https://x/1"


def test_extract_signals_empty():
    assert extract_signals([]) == []


def test_draft_includes_facts():
    d = draft_referral_request("Ana", "AI Engineer", ["Built X at Y", "3 yoe"])
    assert "Ana" in d and "Built X at Y" in d and "AI Engineer" in d


def test_draft_refuses_without_facts():
    with pytest.raises(ValueError):
        draft_referral_request("Ana", "Role", [])


class Q:
    def __init__(self, data=None):
        self._data = data

    def select(self, *a):
        return self

    def eq(self, *a):
        return self

    def single(self):
        return self

    def execute(self):
        return self

    @property
    def data(self):
        return self._data

    def insert(self, row):
        return Q([{**row, "id": "r1"}])

    def update(self, row):
        return Q([])

    def upsert(self, row, **k):
        return Q([{**row}])


class FakeSB:
    def __init__(self, invites=None):
        self.invites = invites

    def table(self, name):
        if name == "invites":
            return Q(self.invites)
        return Q([])


def test_scan_counts_unmatched_without_storing():
    referral_mod.supabase = lambda: FakeSB()
    c = TestClient(app, raise_server_exceptions=False)
    r = c.post(
        "/referrals/scan",
        json={"posts": [{"url": "u", "text": "happy to refer!"}]},
        headers={"Authorization": "Bearer dev:u"},
    )
    assert r.json() == {"found": 1, "stored": 0}


def test_scan_rejects_anonymous():
    c = TestClient(app, raise_server_exceptions=False)
    assert c.post("/referrals/scan", json={"posts": []}).status_code == 401


def test_invite_create_rejects_bad_email():
    invites_mod.supabase = lambda: FakeSB()
    c = TestClient(app, raise_server_exceptions=False)
    assert (
        c.post(
            "/invites/create",
            json={"email": "nope"},
            headers={"Authorization": "Bearer dev:admin"},
        ).status_code
        == 400
    )


def test_invite_accept_bad_token_404():
    invites_mod.supabase = lambda: FakeSB([])
    c = TestClient(app, raise_server_exceptions=False)
    assert (
        c.post("/invites/accept", json={"token": "bad", "user_id": "u"}).status_code
        == 404
    )
