from datetime import datetime, timedelta, timezone

from app.workers import matching
from app.workers.matching import days_old, location_ok, score_posting, title_match
from tests.support import MiniDB
from tests.test_direct_feed import direct_source

NOW = datetime(2026, 9, 11, tzinfo=timezone.utc)


def test_days_old_prefers_posted_at():
    p = {
        "posted_at": (NOW - timedelta(days=3)).isoformat(),
        "first_seen_at": NOW.isoformat(),
    }
    assert days_old(p, NOW) == 3


def test_days_old_missing_is_zero():
    assert days_old({}, NOW) == 0


def test_title_match_finds_role():
    ok, role = title_match("Senior AI Engineer", ["ai engineer"])
    assert ok and role == "ai engineer"


def test_title_match_rejects():
    ok, _ = title_match("Staff Accountant", ["ai engineer"])
    assert not ok


def test_empty_roles_match_all():
    assert title_match("Anything", [])[0] is True


def test_india_remote_eligibility():
    locations = ["Pune", "Remote"]
    assert not location_ok("Remote - US", locations)
    assert not location_ok("US, Remote", locations)
    assert not location_ok(
        "Remote", locations, "<p>Remote within the United States</p>"
    )
    assert location_ok("Remote", locations, "Remote within the United States or India.")
    assert location_ok("Remote - India", locations)
    assert location_ok("Remote - Worldwide", locations)
    assert not location_ok("Remote", locations)


def test_location_filter_blocks():
    assert location_ok("Berlin, DE", ["Bengaluru"]) is False


def test_score_boosts_low_competition():
    profile = {"target_roles": ["engineer"], "locations": []}
    fresh_small = {
        "title": "AI Engineer",
        "location": "Remote",
        "verification": "VERIFIED",
        "first_seen_at": NOW.isoformat(),
        "companies": {"team_size": 30},
    }
    stale_big = {
        "title": "AI Engineer",
        "location": "Remote",
        "verification": "VERIFIED",
        "posted_at": (NOW - timedelta(days=30)).isoformat(),
        "companies": {"team_size": 8000},
    }
    assert (
        score_posting(fresh_small, profile, NOW)["score"]
        > score_posting(stale_big, profile, NOW)["score"]
    )


def test_score_returns_none_on_filter_miss():
    assert (
        score_posting({"title": "Accountant"}, {"target_roles": ["engineer"]}, NOW)
        is None
    )


def test_remote_only_profile_needs_country_context_for_us_roles():
    assert not location_ok("Remote — US", ["Remote"])
    assert not location_ok(
        "Remote", ["Remote"], "Candidates must live in the United States"
    )
    assert not location_ok(
        "Remote",
        ["Remote"],
        "Only applicants legally authorized to work in the United States will be considered.",
        "Pune",
    )
    assert location_ok("Remote - India", ["Remote"], home="Pune")
    assert location_ok("Remote - US", ["Remote"], home="United States")
    assert not location_ok("Hybrid - Pune", ["Remote"], home="Pune")


async def test_matching_checks_active_postings_after_many_closures(monkeypatch):
    db = MiniDB(
        seed={
            "profiles": [
                {
                    "user_id": "india",
                    "target_roles": ["Engineer"],
                    "locations": ["Remote"],
                    "work_authorization": "India",
                }
            ],
            "postings": [
                {
                    **direct_source(f"old-{i}"),
                    "id": f"old-{i}",
                    "title": "Engineer",
                    "location": "Remote",
                    "verification": "EXPIRED",
                    "last_seen_at": NOW.isoformat(),
                }
                for i in range(210)
            ]
            + [
                {
                    **direct_source("new"),
                    "id": "new",
                    "title": "Engineer",
                    "location": "Remote - India",
                    "verification": "VERIFIED",
                    "last_seen_at": NOW.isoformat(),
                }
            ],
        }
    )
    monkeypatch.setattr(matching, "supabase", lambda: db)
    assert await matching.run_matching("india") == {"matched": 1}
    assert [row["posting_id"] for row in db.tables["matches"]] == ["new"]


def test_verified_matching_requires_fit_and_explicit_india_access():
    profile = {
        "location": "Pune",
        "locations": ["Pune", "India", "Remote"],
        "work_authorization": "India",
        "seniority": "entry",
        "target_roles": ["AI Engineer"],
    }
    base = {
        "title": "AI Engineer",
        "location": "Remote - India",
        "verification": "VERIFIED",
        "jd_text": "<p>1–3 years of experience</p>",
    }
    assert score_posting(base, profile, NOW)
    assert score_posting(base | {"location": "Mumbai"}, profile, NOW)
    for change in (
        {"location": "Remote"},
        {"location": "Remote - Germany"},
        {"location": "Remote - Worldwide", "jd_text": "Must be based in Germany."},
        {"location": "Remote - Worldwide", "jd_text": "Worldwide, excluding India."},
        {"location": "Remote - Anywhere in Europe"},
        {"location": "Remote", "jd_text": "Our customers are in India."},
        {"verification": "UNCERTAIN"},
        {"verification": None},
        {"title": "Senior AI Engineer"},
        {"jd_text": "10+ years of experience required"},
        {"title": "Paid Engineer"},
    ):
        assert score_posting(base | change, profile, NOW) is None, change
    priorities = [
        score_posting(base | {"location": label}, profile, NOW)
        for label in ["Pune, India", "Remote - India", "Remote - Worldwide"]
    ]
    assert [p["reasons_json"]["geography"] for p in priorities] == [
        "Pune",
        "India",
        "Global",
    ]
    assert priorities[0]["score"] > priorities[1]["score"] > priorities[2]["score"]


async def test_matching_pages_verified_catalog_and_keeps_saved_application_state(
    monkeypatch,
):
    postings = [
        {
            **direct_source(f"p{i:04}"),
            "id": f"p{i:04}",
            "title": "AI Engineer" if i >= 230 else "Accountant",
            "location": "Remote - India",
            "verification": "VERIFIED",
        }
        for i in range(550)
    ]
    db = MiniDB(
        seed={
            "profiles": [
                {
                    "user_id": "u",
                    "target_roles": ["AI Engineer"],
                    "locations": ["Remote"],
                    "work_authorization": "India",
                }
            ],
            "postings": postings,
            "matches": [
                {
                    "id": "saved-match",
                    "user_id": "u",
                    "posting_id": "p0230",
                    "status": "saved",
                }
            ],
        }
    )
    monkeypatch.setattr(matching, "supabase", lambda: db)
    assert await matching.run_matching("u") == {"matched": 320}
    assert {m["posting_id"] for m in db.tables["matches"]} == {
        f"p{i:04}" for i in range(230, 550)
    }
    row = next(row for row in db.tables["matches"] if row["id"] == "saved-match")
    assert row["status"] == "saved"
    assert await matching.run_matching("u") == {"matched": 320}
    assert len(db.tables["matches"]) == 320
