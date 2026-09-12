"""P1: source registry, health, circuit breaker, conditional cache, robots handling.
Principle: PUBLIC + PERMITTED + POLITE. Fewer requests, never better evasion (§8-9)."""

from __future__ import annotations

import time
from urllib.parse import urlparse

HEALTHY, DEGRADED, PAUSED = "HEALTHY", "DEGRADED", "PAUSED"
FAIL_PAUSE_AT = 5  # consecutive failures -> PAUSED
FAIL_DEGRADE_AT = 2  # consecutive failures -> DEGRADED


def domain_of(url: str) -> str:
    return urlparse(url or "").netloc.lower()


def should_poll(source: dict, now: float | None = None) -> bool:
    """Circuit breaker: PAUSED never polls; interval + backoff gate the rest."""
    if (source.get("source_health") or HEALTHY) == PAUSED:
        return False
    now = now if now is not None else time.time()
    last = source.get("last_checked") or 0
    fails = source.get("consecutive_failures", 0) or 0
    interval = (source.get("crawl_interval_s") or 900) * (2 ** min(fails, 4))
    return (now - last) >= interval


def record_success(source: dict, now: float | None = None) -> dict:
    now = now if now is not None else time.time()
    return {
        **source,
        "last_checked": now,
        "last_success": now,
        "consecutive_failures": 0,
        "source_health": HEALTHY,
    }


def record_failure(source: dict, now: float | None = None) -> dict:
    now = now if now is not None else time.time()
    fails = (source.get("consecutive_failures", 0) or 0) + 1
    health = (
        PAUSED
        if fails >= FAIL_PAUSE_AT
        else DEGRADED
        if fails >= FAIL_DEGRADE_AT
        else HEALTHY
    )
    return {
        **source,
        "last_checked": now,
        "last_failure": now,
        "consecutive_failures": fails,
        "source_health": health,
    }


def health_from_counters(
    ok_2xx: int, rate_429: int, err_5xx: int, timeouts: int
) -> str:
    """Roll up §50 counters into a verdict. 429s = slow down, never push harder."""
    total = ok_2xx + rate_429 + err_5xx + timeouts
    if total == 0:
        return HEALTHY
    bad = (rate_429 + err_5xx + timeouts) / total
    if err_5xx / total > 0.5 or timeouts / total > 0.5:
        return PAUSED
    if bad > 0.2:
        return DEGRADED
    return HEALTHY


def conditional_headers(cached: dict | None) -> dict:
    """ETag / Last-Modified passthrough (§8): unchanged sources cost ~zero bytes."""
    headers: dict[str, str] = {}
    if not cached:
        return headers
    if cached.get("etag"):
        headers["If-None-Match"] = cached["etag"]
    if cached.get("last_modified"):
        headers["If-Modified-Since"] = cached["last_modified"]
    return headers


def robots_allows(robots_txt: str | None, path: str = "/") -> bool:
    """Conservative robots check: any explicit Disallow covering our paths -> False.
    Absent/empty robots -> True (public career pages want indexing)."""
    if not robots_txt or not robots_txt.strip():
        return True
    disallows = []
    in_global = False
    for line in robots_txt.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        low = line.lower()
        if low.startswith("user-agent:"):
            in_global = "*" in line
        elif in_global and low.startswith("disallow:"):
            rule = line.split(":", 1)[1].strip()
            if rule:
                disallows.append(rule)
    if "/" in disallows:
        return False
    return not any(path.startswith(d) for d in disallows if d)
