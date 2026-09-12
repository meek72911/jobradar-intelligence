"""Cache-first fetch (§22) + smart-poll priority (§21) + yield rank (§24) +
version recording (§15/§19). Fewer requests, never better evasion."""

from __future__ import annotations

import time

from ..lib.canonical import content_hash


class FetchCache:
    """ETag/Last-Modified/content-hash cache. 304s and unchanged bodies cost nothing."""

    def __init__(self, ttl_s: int = 3600):
        self.ttl_s = ttl_s
        self._store: dict[str, dict] = {}

    def headers_for(self, url: str) -> dict:
        from ..lib.discovery_policy import conditional_headers

        return conditional_headers(self._store.get(url))

    def put(
        self,
        url: str,
        body: str,
        etag: str | None = None,
        last_modified: str | None = None,
        now: float | None = None,
    ) -> bool:
        """Store body; returns True if content CHANGED (new or different hash)."""
        now = now if now is not None else time.time()
        h = content_hash(body)
        prev = self._store.get(url)
        changed = prev is None or prev["hash"] != h
        self._store[url] = {
            "hash": h,
            "etag": etag,
            "last_modified": last_modified,
            "fetched_at": now,
            "body": body,
        }
        return changed

    def get(self, url: str, now: float | None = None) -> str | None:
        now = now if now is not None else time.time()
        hit = self._store.get(url)
        if hit and (now - hit["fetched_at"]) <= self.ttl_s:
            return hit["body"]
        return None


def source_priority(
    source: dict, momentum: dict | None = None, is_target: bool = False
) -> str:
    """§21 tier: HIGH (target/high-momentum/recently active) / NORMAL / LOW (inactive)."""
    if is_target:
        return "HIGH"
    health = source.get("source_health") or "HEALTHY"
    if health == "PAUSED":
        return "LOW"
    m = momentum or {}
    if m.get("level") == "HIGH" or (m.get("added_24h", 0) or 0) > 0:
        return "HIGH"
    fails = source.get("consecutive_failures", 0) or 0
    if fails > 0 or health == "DEGRADED":
        return "LOW"
    return "NORMAL"


POLL_SECONDS = {"HIGH": 900, "NORMAL": 3600, "LOW": 21600}


def yield_rank(stats: list[dict]) -> list[dict]:
    """§24: jobs-per-request ranks sources. High yield = poll first, not more often."""
    ranked = []
    for s in stats:
        reqs = max(1, s.get("requests", 0))
        ranked.append({**s, "yield": round((s.get("jobs", 0) or 0) / reqs, 2)})
    return sorted(ranked, key=lambda r: -r["yield"])


def version_update(old_hash: str | None, jd_text: str, now: str | None = None) -> dict:
    """§15/§19: NEW vs UPDATED vs unchanged. Returns version-row fields."""
    from ..lib.canonical import version_changed

    changed, new_hash = version_changed(old_hash, jd_text or "")
    return {
        "content_hash": new_hash,
        "changed": changed,
        "status": "NEW"
        if old_hash is None
        else ("UPDATED" if changed else "UNCHANGED"),
    }
