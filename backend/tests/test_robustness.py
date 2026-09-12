"""Advanced robustness: garbage-in must never crash, only filter or default.
Mirrors the ATS reality — these APIs answer 200 OK with lies and half-rows."""

from app.lib.fabcheck import bullet_supported, check_tailored, tokens
from app.lib.hn import parse_hn_comment
from app.lib.inbox import parse_status
from app.lib.referral import extract_signals
from app.workers.discovery import normalize_greenhouse, normalize_lever
from app.workers.matching import (
    competition_score,
    days_old,
    location_ok,
    score_posting,
    title_match,
)
from app.workers.sourcing import is_low_competition
from app.workers.workday_discovery import normalize_stub, parse_board_url

GARBAGE = [None, "", {}, [], 0, "   ", "\x00", "null", "undefined", "N/A", 12345, ["x"]]


def _str(v):
    return v if isinstance(v, str) else ""


def test_normalizers_survive_garbage():
    for g in GARBAGE:
        d = {
            "id": 1,
            "title": _str(g),
            "location": g,
            "absolute_url": _str(g),
            "content": _str(g),
        }
        row = normalize_greenhouse("c", d)
        assert row["company_id"] == "c" and isinstance(row["ats_job_id"], str)
        l = {
            "id": "x",
            "text": _str(g),
            "categories": g if isinstance(g, dict) else {},
            "createdAt": g if isinstance(g, (int, float)) else None,
        }
        row = normalize_lever("c", l)
        assert row["ats_job_id"] == "x"


def test_matching_helpers_survive_garbage():
    for g in GARBAGE:
        s = _str(g)
        title_match(s, ["eng"])
        location_ok(s if g is None or isinstance(g, str) else None, ["Remote"])
        days_old({"posted_at": s}, None)
        competition_score(g if isinstance(g, int) else None, 5)
        score_posting(
            {"title": s, "location": None}, {"target_roles": [], "locations": []}
        )


def test_parsers_survive_garbage():
    for g in GARBAGE:
        s = _str(g)
        parse_status(s, s)
        parse_hn_comment(s)
        extract_signals([{"text": s, "url": s}] if s else [])
        check_tailored({"bullets": [s]}, s)
        bullet_supported(s, tokens(s))
        parse_board_url(s)
        is_low_competition({"team_size": g, "funding_date": s})
        normalize_stub(
            "c",
            {"host": "h", "site": "s"},
            {"title": s or None, "externalPath": s or None},
        )


def test_workday_ats_job_id_bounded():
    row = normalize_stub(
        "c", {"host": "h", "site": "s"}, {"title": "T", "externalPath": "/" + "x" * 500}
    )
    assert row is not None and len(row["ats_job_id"]) <= 120


def test_lever_bad_timestamp_is_none():
    assert (
        normalize_lever("c", {"id": "x", "createdAt": "yesterday"})["posted_at"] is None
    )
    assert normalize_lever("c", {"id": "x"})["posted_at"] is None
