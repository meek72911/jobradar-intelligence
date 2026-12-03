"""Advanced contract tests: full user journeys against MiniDB (real query semantics).
Seed → tailor → approve → receipt → feed/tracker/metric → inbox → referral → invites → submit.
Any break in the chain fails loudly."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient

import app.routes.applications as apps_mod
import app.routes.inbox as inbox_mod
import app.routes.invites as invites_mod
import app.routes.metrics as metrics_mod
import app.routes.referral as referral_mod
import app.routes.submit as submit_mod
import app.workers.matching as matching_mod
from app.main import app
from tests.support import MiniDB
from tests.test_direct_feed import direct_source

SRC = "Senior AI Engineer at Acme 2021-2026. Built realtime inference pipeline serving 10k rps. Python Kubernetes."


def seed():
    return MiniDB(
        seed={
            "profiles": [
                {
                    "user_id": "u",
                    "target_roles": ["AI Engineer"],
                    "locations": ["Remote"],
                    "work_authorization": "India",
                }
            ],
            "resumes": [
                {
                    "id": "res1",
                    "user_id": "u",
                    "variant_key": "base",
                    "source_text": SRC,
                    "version": 1,
                }
            ],
            "companies": [
                {
                    "id": "c1",
                    "name": "Acme",
                    "ats_type": "greenhouse",
                    "team_size": 45,
                    "ats_board_token": "acme",
                }
            ],
            "postings": [
                {
                    "id": "p1",
                    "company_id": "c1",
                    "ats_job_id": "11",
                    "title": "AI Engineer",
                    "location": "Remote - India",
                    "verification": "VERIFIED",
                    "url": "https://boards.greenhouse.io/acme/jobs/11",
                    "jd_text": "Build realtime inference pipelines with Python",
                    "first_seen_at": "2026-09-10T00:00:00+00:00",
                    "companies": {"name": "Acme", "team_size": 45},
                }
            ],
            "matches": [
                {
                    "id": "m1",
                    "user_id": "u",
                    "posting_id": "p1",
                    "score": 0.9,
                    "status": "pending",
                    "postings": {
                        **direct_source(),
                        "title": "AI Engineer",
                        "location": "Remote - India",
                        "verification": "VERIFIED",
                        "jd_text": "Build realtime inference pipelines with Python",
                    },
                }
            ],
        }
    )


async def fake_tailor(source, jd):
    return {
        "bullets": ["Built realtime inference pipeline serving 10k rps at Acme"],
        "summary": "Senior AI Engineer",
        "added": [],
        "removed": [],
    }


def wire(db):
    apps_mod.supabase = lambda: db
    apps_mod.tailor = fake_tailor
    metrics_mod.supabase = lambda: db
    inbox_mod.supabase = lambda: db
    referral_mod.supabase = lambda: db
    invites_mod.supabase = lambda: db
    submit_mod.supabase = lambda: db
    matching_mod.supabase = lambda: db


AUTH = {"Authorization": "Bearer dev:u"}


def test_full_journey():
    wire(seed())
    c = TestClient(app, raise_server_exceptions=False)

    r = c.post("/tailoring/run/m1", headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.json()["fabcheck"]["ok"] is True

    r = c.post(
        "/approvals/m1/approve", params={"resume_version": 1}, json={}, headers=AUTH
    )
    assert r.status_code == 200, r.text
    app_id = r.json()["id"]
    assert r.json()["approval_state"] == "approved"

    r = c.post(f"/applications/{app_id}/receipt", json={"note": "manual"}, headers=AUTH)
    assert r.status_code == 200, r.text

    feed = c.get("/feed/u", headers=AUTH).json()
    assert len(feed) == 1 and feed[0]["status"] == "applied"

    assert len(c.get("/tracker/u", headers=AUTH).json()) == 1

    m = c.get("/metrics/interviews/u", headers=AUTH).json()
    assert m["applied"] == 1 and m["invites_per_100"] == 0.0

    r = c.post(
        "/inbox/parse",
        json={
            "subject": "Interview next steps",
            "snippet": "schedule a call for an interview",
            "application_id": app_id,
        },
        headers=AUTH,
    )
    assert r.json()["suggestion"]["status"] == "Interviewing"
    m2 = c.get("/metrics/interviews/u", headers=AUTH).json()
    assert m2["invites_per_100"] == 100.0


def test_matching_run_writes_scored_match():
    db = seed()
    db.tables["matches"] = []
    posting = db.tables["postings"][0]
    provenance = direct_source()
    provenance["companies"].update(posting["companies"])
    posting.update(provenance)
    db.tables["postings"][0]["first_seen_at"] = datetime.now(timezone.utc).isoformat()
    wire(db)
    c = TestClient(app, raise_server_exceptions=False)
    r = c.post("/matching/run/u", headers=AUTH)
    assert r.json() == {"ok": True, "user_id": "u"}
    rows = db.tables["matches"]
    assert len(rows) == 1 and rows[0]["score"] > 0.7
    assert rows[0]["reasons_json"]["competition"] < 0.4


def test_approved_submit_end_to_end(monkeypatch):
    wire(seed())
    c = TestClient(app, raise_server_exceptions=False)
    app_id = c.post(
        "/approvals/m1/approve", params={"resume_version": 1}, json={}, headers=AUTH
    ).json()["id"]

    async def fake_dispatch(ats, url, answers, resume=""):
        return True, ["submit: clicked", "confirm: SUBMITTED"]

    monkeypatch.setattr(submit_mod, "dispatch_submit", fake_dispatch)

    r = c.post(f"/applications/{app_id}/submit", json={}, headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True
    assert r.json()["receipt"]["method"] == "playwright"


def test_referral_draft_and_invite_cycle():
    wire(seed())
    c = TestClient(app, raise_server_exceptions=False)
    d = c.post(
        "/referrals/draft",
        json={
            "user_id": "u",
            "role": "AI Engineer",
            "name": "Ana",
            "facts": ["Built pipelines at Acme"],
        },
        headers=AUTH,
    ).json()
    assert "Acme" in d["draft_text"] and d["approved"] is False

    inv = c.post(
        "/invites/create",
        json={"email": "new@x.co"},
        headers={"Authorization": "Bearer dev:admin"},
    ).json()
    assert inv["status"] == "pending" and len(inv["token"]) > 10
    acc = c.post(
        "/invites/accept",
        json={
            "token": inv["token"],
            "user_id": "newbie",
            "target_roles": ["AI Engineer"],
        },
    ).json()
    assert acc["status"] == "accepted"

    # second accept of same token is rejected
    r = c.post("/invites/accept", json={"token": inv["token"], "user_id": "sneaky"})
    assert r.status_code == 400


def test_cross_user_isolation_across_routes():
    wire(seed())
    c = TestClient(app, raise_server_exceptions=False)
    bad = {"Authorization": "Bearer dev:intruder"}
    assert c.get("/feed/u", headers=bad).status_code == 403
    assert c.get("/tracker/u", headers=bad).status_code == 403
    assert c.get("/matches/m1", headers=bad).status_code == 403
    assert c.get("/metrics/interviews/u", headers=bad).status_code == 403


def test_feed_excludes_closed_and_us_only_matches_already_saved():
    db = seed()
    db.tables["profiles"][0]["locations"] = ["Pune", "Remote"]
    db.tables["matches"] = [
        {
            "id": "1",
            "user_id": "u",
            "score": 1,
            "postings": {
                **direct_source(),
                "title": "AI Engineer",
                "verification": "EXPIRED",
                "location": "Remote - India",
            },
        },
        {
            "id": "2",
            "user_id": "u",
            "score": 0.99,
            "postings": {
                **direct_source(),
                "title": "AI Engineer",
                "verification": "VERIFIED",
                "location": "Remote - United States",
            },
        },
        {
            "id": "3",
            "user_id": "u",
            "score": 0.97,
            "postings": {
                **direct_source(),
                "title": "AI Engineer",
                "verification": "VERIFIED",
                "location": "Remote",
                "jd_text": "<p>This position is remote within the United States.</p>",
            },
        },
        {
            "id": "4",
            "user_id": "u",
            "score": 0.8,
            "postings": {
                **direct_source(),
                "title": "AI Engineer",
                "verification": "VERIFIED",
                "location": "Remote - India",
            },
        },
        {
            "id": "5",
            "user_id": "other",
            "score": 0.8,
            "postings": {
                **direct_source(),
                "title": "AI Engineer",
                "verification": "VERIFIED",
                "location": "Remote - India",
            },
        },
    ]
    wire(db)
    with TestClient(app) as client:
        response = client.get("/feed/u", headers=AUTH)
        assert response.status_code == 200
        assert [match["id"] for match in response.json()] == ["4"]


def test_feed_default_and_compact_300_result_limit():
    db = seed()
    db.tables["matches"] = [
        {
            "id": f"m{i:04}",
            "user_id": "u",
            "score": (400 - i) / 400,
            "postings": {
                **direct_source(),
                "title": "AI Engineer",
                "verification": "VERIFIED" if i else "UNCERTAIN",
                "location": "Remote - India",
                "jd_text": "Employer evidence for the location filter.",
            },
        }
        for i in range(325)
    ]
    wire(db)
    with TestClient(app) as client:
        default = client.get("/feed/u", headers=AUTH).json()
        assert len(default) == 50 and "jd_text" in default[0]["postings"]
        compact = client.get("/feed/u?limit=300&compact=true", headers=AUTH).json()
        assert len(compact) == 300
        assert [row["id"] for row in compact] == [f"m{i:04}" for i in range(1, 301)]
        assert all("jd_text" not in row["postings"] for row in compact)
        assert client.get("/feed/u?limit=301", headers=AUTH).status_code == 422
