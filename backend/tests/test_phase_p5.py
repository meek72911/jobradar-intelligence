"""P5 tests: outcome learning, watch/skip triage, watchlist, brief, analytics."""

from fastapi.testclient import TestClient

import app.routes.applications as apps_mod
import app.routes.intel as intel_mod
from app.lib.outcome import personal_ranking, source_effectiveness
from app.main import app
from tests.support import MiniDB
from tests.test_direct_feed import direct_source

AUTH = {"Authorization": "Bearer dev:u"}


def test_source_effectiveness_ranks_by_rate():
    apps = [
        {
            "source": "hn",
            "approved": True,
            "applied": True,
            "interview": True,
            "offer": False,
        },
        {
            "source": "hn",
            "approved": True,
            "applied": True,
            "interview": False,
            "offer": False,
        },
        {
            "source": "boards",
            "approved": True,
            "applied": True,
            "interview": False,
            "offer": False,
        },
    ]
    out = source_effectiveness(apps)
    assert out[0] == {
        "source": "hn",
        "matched": 2,
        "approved": 2,
        "applied": 2,
        "interviews": 1,
        "offers": 0,
        "interview_rate": 0.5,
    }
    assert source_effectiveness([]) == []


def test_personal_ranking_needs_samples():
    outcomes = (
        [
            {
                "role": "Full-stack",
                "size": "20-200",
                "source": "feed",
                "signal": "fresh",
                "interview": True,
            }
        ]
        * 3
        + [
            {
                "role": "Full-stack",
                "size": "20-200",
                "source": "feed",
                "signal": "fresh",
                "interview": False,
            }
        ]
        + [{"role": "Exec", "interview": True}]
    )
    r = personal_ranking(outcomes)
    assert r["applications"] == 5 and r["response_rate"] == 0.8
    assert r["best"]["role"]["value"] == "Full-stack"
    assert r["best"]["size"]["value"] == "20-200"
    assert r["best"]["signal"]["value"] == "fresh"
    assert personal_ranking([]) == {
        "applications": 0,
        "interviews": 0,
        "response_rate": 0.0,
        "best": {"role": None, "size": None, "source": None, "signal": None},
        "all": {"role": [], "size": [], "source": [], "signal": []},
    }


def _db():
    return MiniDB(
        seed={
            "profiles": [
                {
                    "user_id": "u",
                    "location": "Pune",
                    "locations": ["Pune", "India", "Remote"],
                    "work_authorization": "India",
                    "target_roles": ["AI Engineer"],
                    "seniority": "entry",
                }
            ],
            "matches": [
                {
                    "id": "m1",
                    "user_id": "u",
                    "posting_id": "p1",
                    "score": 0.9,
                    "status": "pending",
                    "reasons_json": {"role": "AI Engineer", "competition": 0.1},
                    "postings": {
                        **direct_source(),
                        "title": "AI Engineer",
                        "location": "Remote - India",
                        "verification": "VERIFIED",
                    },
                },
                {
                    "id": "m2",
                    "user_id": "u",
                    "posting_id": "p2",
                    "score": 0.5,
                    "status": "pending",
                    "reasons_json": {},
                    "postings": {
                        **direct_source(),
                        "title": "AI Engineer, Integrations",
                        "location": "Mumbai",
                        "verification": "VERIFIED",
                    },
                },
            ],
            "receipts": [{"id": "r1", "user_id": "u", "application_id": "a1"}],
            "status_updates": [
                {
                    "user_id": "u",
                    "application_id": "a1",
                    "parsed_status": "Interviewing",
                }
            ],
        }
    )


def _wire(db):
    intel_mod.supabase = lambda: db
    apps_mod.supabase = lambda: db


def test_brief_top3():
    _wire(_db())
    c = TestClient(app, raise_server_exceptions=False)
    b = c.get("/brief/u", headers=AUTH).json()
    assert b["matched"] == 2 and b["low_competition"] == 1 and len(b["top"]) == 1
    assert b["top"][0]["company"] == "Acme" and len(b["top"][0]["why"]) <= 4


def test_brief_rejects_cross_user():
    _wire(_db())
    c = TestClient(app, raise_server_exceptions=False)
    assert (
        c.get("/brief/u", headers={"Authorization": "Bearer dev:x"}).status_code == 403
    )


def test_watchlist_cycle():
    db = _db()
    _wire(db)
    c = TestClient(app, raise_server_exceptions=False)
    assert c.get("/watchlist/u", headers=AUTH).json() == []
    c.post("/watchlist/u", json={"company_id": "c1"}, headers=AUTH)
    assert len(c.get("/watchlist/u", headers=AUTH).json()) == 1
    assert c.delete("/watchlist/u/c1", headers=AUTH).json() == {"ok": True}
    assert c.get("/watchlist/u", headers=AUTH).json() == []
    assert c.post("/watchlist/u", json={}, headers=AUTH).status_code == 400


def test_skip_stores_why_not():
    db = _db()
    _wire(db)
    c = TestClient(app, raise_server_exceptions=False)
    r = c.patch(
        "/matches/m2",
        json={"status": "skipped", "reason": "Seniority too high"},
        headers=AUTH,
    )
    assert r.json() == {"ok": True, "status": "skipped"}
    m = next(x for x in db.tables["matches"] if x["id"] == "m2")
    assert m["reasons_json"]["skip_reason"] == "Seniority too high"


def test_watch_status_allowed():
    db = _db()
    _wire(db)
    c = TestClient(app, raise_server_exceptions=False)
    assert (
        c.patch("/matches/m1", json={"status": "watch"}, headers=AUTH).json()["status"]
        == "watch"
    )


def test_analytics_from_real_outcomes():
    _wire(_db())
    c = TestClient(app, raise_server_exceptions=False)
    a = c.get("/analytics/u", headers=AUTH).json()
    assert a["sources"][0]["interview_rate"] == 1.0
    assert a["personal"]["response_rate"] == 1.0


def test_brief_uses_home_location_and_ignores_closed_matches():
    db = _db()
    db.tables["profiles"] = [
        {"user_id": "u", "location": "Pune", "locations": ["Remote"]},
    ]
    db.tables["matches"] = [
        {
            "id": "closed",
            "user_id": "u",
            "score": 0.99,
            "reasons_json": {"competition": 0.1},
            "postings": {
                **direct_source(),
                "title": "Closed",
                "location": "Remote - India",
                "verification": "EXPIRED",
            },
        },
        {
            "id": "foreign",
            "user_id": "u",
            "score": 0.95,
            "reasons_json": {"competition": 0.1},
            "postings": {
                **direct_source(),
                "title": "US only",
                "location": "Remote - US",
                "verification": "VERIFIED",
            },
        },
        {
            "id": "open",
            "user_id": "u",
            "score": 0.9,
            "reasons_json": {"competition": 0.0},
            "postings": {
                **direct_source(),
                "title": "India",
                "location": "Remote - India",
                "verification": "VERIFIED",
            },
        },
    ]
    _wire(db)
    with TestClient(app) as client:
        brief = client.get("/brief/u", headers=AUTH).json()
    assert brief["checked"] == 3
    assert brief["matched"] == 1
    assert [job["title"] for job in brief["top"]] == ["India"]


def test_brief_rechecks_feed_eligibility_for_existing_matches(monkeypatch):
    db = _db()
    profile = db.tables["profiles"][0]
    profile["location"] = ""
    profile["locations"] = ["Remote"]
    base = {
        **direct_source(),
        "title": "AI Engineer",
        "location": "Remote - India",
        "verification": "VERIFIED",
    }
    cases = [
        ("right", base),
        ("foreign", {**base, "location": "Remote - US"}),
        ("no-country", {**base, "location": "Remote"}),
        ("senior", {**base, "title": "Senior AI Engineer"}),
        (
            "experience",
            {**base, "jd_text": "Five years required; 5+ years of experience."},
        ),
        ("wrong-role", {**base, "title": "Sales Engineer"}),
        ("unverified", {**base, "verification": "UNCERTAIN"}),
        ("closed", {**base, "verification": "EXPIRED"}),
    ]
    db.tables["matches"] = [
        {
            "id": key,
            "user_id": "u",
            "score": 0.95,
            "reasons_json": {"competition": 0.1},
            "postings": posting,
        }
        for key, posting in cases
    ]

    # MiniDB does not implement SELECT projections. Apply the projection here
    # so a missing profile field fails as it would against PostgREST.
    table = db.table

    def project_profile(name):
        query = table(name)
        if name == "profiles":
            execute = query.execute

            def select(columns):
                def execute_projection():
                    result = execute()
                    if result.data is not None:
                        result.data = {
                            key: result.data[key]
                            for key in columns.split(",")
                            if key in result.data
                        }
                    return result

                monkeypatch.setattr(query, "execute", execute_projection)
                return query

            monkeypatch.setattr(query, "select", select)
        return query

    monkeypatch.setattr(db, "table", project_profile)
    _wire(db)
    with TestClient(app) as client:
        brief = client.get("/brief/u", headers=AUTH).json()
        feed = client.get("/feed/u", headers=AUTH).json()

    assert brief["checked"] == len(cases)
    assert brief["matched"] == 1
    assert [job["title"] for job in brief["top"]] == ["AI Engineer"]
    assert [match["id"] for match in feed] == ["right"]
