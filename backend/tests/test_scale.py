"""Scale-discovery tests: cache, priority, yield, versioning, funding, momentum, graph."""

from datetime import datetime, timezone

from app.lib.canonical import stamp_seen
from app.lib.company_graph import assemble_company, compute_momentum, funding_signal
from app.lib.fetch_cache import (
    POLL_SECONDS,
    FetchCache,
    source_priority,
    version_update,
    yield_rank,
)

NOW = datetime(2026, 9, 12, 12, tzinfo=timezone.utc)


def test_cache_hit_and_change_detection():
    c = FetchCache(ttl_s=3600)
    assert c.get("u") is None
    assert c.put("u", "body-v1") is True
    assert c.get("u") == "body-v1"
    assert c.put("u", "body-v1") is False
    assert c.put("u", "body-v2") is True
    assert c.headers_for("u") == {}
    c.put("u", "body-v2", etag='"e1"', last_modified="Wed")
    assert c.headers_for("u") == {"If-None-Match": '"e1"', "If-Modified-Since": "Wed"}


def test_cache_ttl_expiry():
    c = FetchCache(ttl_s=10)
    c.put("u", "b", now=100.0)
    assert c.get("u", now=105.0) == "b"
    assert c.get("u", now=200.0) is None


def test_priority_tiers():
    assert source_priority({}, {"level": "HIGH"}, True) == "HIGH"
    assert source_priority({"source_health": "PAUSED"}) == "LOW"
    assert source_priority({}, {"level": "HIGH", "added_24h": 2}) == "HIGH"
    assert source_priority({"source_health": "DEGRADED"}) == "LOW"
    assert source_priority({"consecutive_failures": 3}) == "LOW"
    assert source_priority({}) == "NORMAL"
    assert POLL_SECONDS == {"HIGH": 900, "NORMAL": 3600, "LOW": 21600}


def test_yield_rank():
    out = yield_rank(
        [
            {"source": "a", "jobs": 40, "requests": 1},
            {"source": "b", "jobs": 3, "requests": 15},
            {"source": "c", "jobs": 0, "requests": 0},
        ]
    )
    assert [r["source"] for r in out] == ["a", "b", "c"]
    assert out[0]["yield"] == 40.0


def test_version_update_states():
    assert version_update(None, "jd")["status"] == "NEW"
    v = version_update(None, "jd")
    assert version_update(v["content_hash"], "jd")["status"] == "UNCHANGED"
    assert version_update(v["content_hash"], "jd changed")["status"] == "UPDATED"


def test_funding_signal():
    s = funding_signal("Acme raised $12M Series A to hire engineers")
    assert s and s["amount"] == "$12M" and "Series A" in (s["round"] or "")
    assert funding_signal("We sell shoes online") is None
    assert funding_signal("") is None


def test_momentum_compute():
    posts = [
        {"title": "AI Engineer", "posted_at": "2026-09-12T10:00:00+00:00"},
        {"title": "Designer", "posted_at": "2026-09-01T00:00:00+00:00"},
        {"title": "Accountant", "posted_at": "2026-08-01T00:00:00+00:00"},
    ]
    m = compute_momentum(posts, NOW)
    assert m["active_jobs"] == 3 and m["added_24h"] == 1 and m["added_7d"] == 1
    assert m["eng_openings"] == 1 and m["level"] in ("HIGH", "MED", "LOW")
    assert compute_momentum([], NOW)["level"] == "LOW"


def test_assemble_company():
    c = assemble_company(
        " Acme ",
        "https://acme.co",
        "https://acme.co/careers",
        {"ats_type": "greenhouse", "board_hint": "acme"},
        {"type": "funding"},
    )
    assert c["name"] == "Acme" and c["ats_type"] == "greenhouse"
    assert c["ats_board_token"] == "acme" and c["source"] == "company-graph"


def test_stamp_seen():
    row = stamp_seen({"title": "T", "jd_text": "desc"}, NOW.isoformat())
    assert row["verification"] == "VERIFIED"
    assert row["last_seen_at"] == NOW.isoformat()
    assert len(row["content_hash"]) == 32
