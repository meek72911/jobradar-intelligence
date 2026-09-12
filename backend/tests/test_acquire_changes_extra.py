"""CHANGES slice extra branches: uncovered lines in diff/salary/freshness.

Pure stdlib — deterministic, no network, no DB.
"""

from app.acquisition import changes as ch
from app.acquisition.changes import (
    absent_signal,
    diff_jobs,
    format_salary_change,
    freshness_priority,
)


def test_parse_dt_edges():
    assert ch._parse_dt(None) is None
    assert ch._parse_dt(True) is None
    assert ch._parse_dt("") is None
    assert ch._parse_dt("not-a-date") is None
    assert ch._parse_dt(12345) is None
    dt = ch._parse_dt("2026-09-01T10:00:00Z")
    assert dt is not None and dt.tzinfo is not None
    naive = ch._parse_dt("2026-09-01T10:00:00")
    assert naive is not None and naive.tzinfo is not None


def test_norm_locations_shapes():
    assert ch._norm_locations(None) == []
    assert ch._norm_locations("  Pune  ") == ["Pune"]
    assert ch._norm_locations("   ") == []
    assert ch._norm_locations(["Pune", " ", "Remote"]) == ["Pune", "Remote"]
    assert ch._norm_locations(42) == ["42"]


def test_fmt_money():
    assert ch._fmt_money(None) == "?"
    assert ch._fmt_money("") == "?"
    assert ch._fmt_money(0) == "0"


def test_salary_change_matrix():
    assert format_salary_change({}, {}) == "No salary info (USD)"
    assert (
        format_salary_change({}, {"salary_min": 10, "salary_max": 20})
        == "Salary added: 10-20 USD"
    )
    assert format_salary_change({}, {"salary": "15 LPA"}) == "Salary added: 15 LPA USD"
    assert format_salary_change({"salary_min": 10, "salary_max": 20}, {}) == (
        "Salary removed (was 10-20 USD)"
    )
    assert (
        format_salary_change({"salary": "15 LPA"}, {})
        == "Salary removed (was 15 LPA USD)"
    )
    assert (
        format_salary_change({"salary_min": 10}, {"salary_min": 10})
        == "Salary unchanged: 10-? USD"
    )
    assert (
        format_salary_change({"salary": "x"}, {"salary": "x"})
        == "Salary unchanged: x USD"
    )
    changed = format_salary_change(
        {"salary_min": 10, "salary_max": 20}, {"salary_min": 12, "salary_max": 22}
    )
    assert changed == "Salary changed from 10-20 USD to 12-22 USD"
    changed_str = format_salary_change({"salary": "a"}, {"salary": "b"})
    assert changed_str == "Salary changed from a USD to b USD"
    inr = format_salary_change({}, {"salary_min": 1, "currency": "INR"}, currency="EUR")
    assert inr.endswith("INR")


def test_diff_jobs_creation_and_garbage():
    created = diff_jobs(None, {"title": "X"})
    assert created["changed"] is True and created["events"][0]["type"] == "JOB_CREATED"
    created2 = diff_jobs("nope", {"title": "X"})  # type: ignore[arg-type]
    assert created2["events"][0]["type"] == "JOB_CREATED"
    assert diff_jobs({}, "nope")["changed"] is False  # type: ignore[arg-type]


def test_diff_jobs_field_branches():
    old = {
        "title": "Backend Eng",
        "description": "d1",
        "requirements": "r1",
        "salary_min": 10,
        "salary_max": 20,
        "currency": "USD",
        "location": "Pune",
        "application_url": "https://a",
    }
    new = dict(old, requirements="r1, r2")
    d = diff_jobs(old, new)
    assert d["changed"] is True
    assert d["fields"]["requirements"] == ("r1", "r1, r2")
    assert d["events"][0]["detail"] == "Updated: requirements"

    d = diff_jobs(old, dict(old, locations=["Pune", "Remote"]))
    assert d["fields"]["location"] == (["Pune"], ["Pune", "Remote"])

    d = diff_jobs(old, dict(old, application_url="https://b"))
    assert d["fields"]["application_url"] == ("https://a", "https://b")

    d = diff_jobs(old, dict(old, salary_min=11))
    assert d["changed"] is True
    assert "salary_change" in d["events"][0]
    assert d["events"][0]["detail"].startswith("Salary changed")

    assert diff_jobs(old, dict(old))["changed"] is False


def test_absent_signal_matrix():
    assert absent_signal(True, False) == {"type": "JOB_CLOSED"}
    assert absent_signal(False, True) == {"type": "JOB_REOPENED"}
    assert absent_signal(True, True) is None
    assert absent_signal(False, False) is None


def test_freshness_tiers():
    assert freshness_priority({}, "2026-09-12T00:00:00Z") == {
        "score": 0.0,
        "tier": "cold",
    }
    assert freshness_priority("nope", "2026-09-12T00:00:00Z") == {
        "score": 0.0,
        "tier": "cold",
    }
    hot = freshness_priority(
        {"date_posted": "2026-09-11T12:00:00Z"}, "2026-09-12T00:00:00Z"
    )
    assert hot["tier"] == "hot" and hot["score"] == 0.929
    warm = freshness_priority(
        {"first_seen_at": "2026-09-09T00:00:00Z"}, "2026-09-12T00:00:00Z"
    )
    assert warm["tier"] == "warm"
    cold = freshness_priority(
        {"last_changed_at": "2026-01-01T00:00:00Z"}, "2026-09-12T00:00:00Z"
    )
    assert cold == {"score": 0.0, "tier": "cold"}
    future = freshness_priority(
        {"date_posted": "2026-09-20T00:00:00Z"}, "2026-09-12T00:00:00Z"
    )
    assert future == {"score": 1.0, "tier": "hot"}
    # invalid now falls back to wall-clock: only tier/shape asserted, never exact
    fb = freshness_priority({"date_posted": "2020-01-01T00:00:00Z"}, "garbage")
    assert fb["tier"] in ("hot", "warm", "cold")
