"""P1 tests: circuit breaker, health rollups, conditional cache, robots gate."""

from app.lib.discovery_policy import (
    conditional_headers,
    domain_of,
    health_from_counters,
    record_failure,
    record_success,
    robots_allows,
    should_poll,
)


def test_paused_never_polls():
    assert (
        should_poll({"source_health": "PAUSED", "last_checked": 0}, now=10**10) is False
    )


def test_interval_and_backoff():
    s = {
        "source_health": "HEALTHY",
        "last_checked": 0,
        "crawl_interval_s": 900,
        "consecutive_failures": 0,
    }
    assert should_poll(s, now=899) is False
    assert should_poll(s, now=901) is True
    s["consecutive_failures"] = 1  # backoff doubles
    assert should_poll(s, now=901) is False
    assert should_poll(s, now=1801) is True


def test_failure_ladder():
    s = {"consecutive_failures": 0}
    s = record_failure(s)
    assert s["source_health"] == "HEALTHY" and s["consecutive_failures"] == 1
    s = record_failure(s)
    assert s["source_health"] == "DEGRADED"
    for _ in range(3):
        s = record_failure(s)
    assert s["source_health"] == "PAUSED" and s["consecutive_failures"] == 5
    assert should_poll(s) is False
    s = record_success(s)
    assert s["source_health"] == "HEALTHY" and s["consecutive_failures"] == 0


def test_health_counters():
    assert health_from_counters(0, 0, 0, 0) == "HEALTHY"
    assert health_from_counters(90, 5, 1, 0) == "HEALTHY"
    assert health_from_counters(60, 30, 5, 5) == "DEGRADED"
    assert health_from_counters(10, 0, 60, 0) == "PAUSED"
    assert health_from_counters(10, 0, 0, 60) == "PAUSED"


def test_conditional_headers():
    assert conditional_headers(None) == {}
    h = conditional_headers({"etag": '"abc"', "last_modified": "Wed, 01 Jan 2026"})
    assert h == {"If-None-Match": '"abc"', "If-Modified-Since": "Wed, 01 Jan 2026"}


def test_robots():
    assert robots_allows(None) is True
    assert robots_allows("") is True
    assert robots_allows("User-agent: *\nDisallow: /talentcommunity/") is True
    assert robots_allows("User-agent: *\nDisallow: /") is False
    assert (
        robots_allows("User-agent: Googlebot\nDisallow: /\nUser-agent: *\nAllow: /")
        is True
    )


def test_domain():
    assert domain_of("https://Boards.Greenhouse.io/acme") == "boards.greenhouse.io"
    assert domain_of("not a url") == ""
