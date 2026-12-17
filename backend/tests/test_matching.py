from datetime import datetime, timedelta, timezone

from app.workers.matching import days_old, location_ok, score_posting, title_match

NOW = datetime(2026, 9, 11, tzinfo=timezone.utc)


def test_days_old_prefers_posted_at():
    p = {
        "posted_at": (NOW - timedelta(days=3)).isoformat(),
        "first_seen_at": NOW.isoformat(),
    }
    assert days_old(p, NOW) == 3


def test_days_old_missing_is_unknown():
    assert days_old({}, NOW) is None


def test_title_match_finds_role():
    ok, role = title_match("Senior AI Engineer", ["ai engineer"])
    assert ok and role == "ai engineer"


def test_title_match_rejects():
    ok, _ = title_match("Staff Accountant", ["ai engineer"])
    assert not ok


def test_empty_roles_match_all():
    assert title_match("Anything", [])[0] is True


def test_location_remote_country_restriction():
    assert location_ok("Remote - US", ["Bengaluru"]) is False
    assert location_ok("India Remote", ["Pune"]) is True
    assert location_ok("Remote", ["Pune"]) is False


def test_location_filter_blocks():
    assert location_ok("Berlin, DE", ["Bengaluru"]) is False


def test_score_boosts_low_competition():
    profile = {"target_roles": ["engineer"], "locations": []}
    fresh_small = {
        "title": "AI Engineer",
        "location": "Remote",
        "posted_at": NOW.isoformat(),
        "companies": {"team_size": 30},
    }
    stale_big = {
        "title": "AI Engineer",
        "location": "Remote",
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
