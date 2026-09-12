"""SourceProfile (§4): the system's memory of how to acquire from a source.
Assembled from source_registry + source_health + source_adapters rows —
no new tables needed beyond 010."""

from __future__ import annotations


def from_rows(
    reg: dict | None, health: dict | None = None, adapter: dict | None = None
) -> dict:
    """Build the full §4 profile. Missing pieces degrade gracefully to UNKNOWN."""
    reg = reg or {}
    health = health or {}
    total = (
        health.get("ok_2xx", 0)
        + health.get("rate_429", 0)
        + health.get("err_5xx", 0)
        + health.get("timeouts", 0)
    )
    return {
        "domain": reg.get("source_url", ""),
        "source_type": reg.get("source_type", "unknown"),
        "ats_type": reg.get("ats_type", "unknown"),
        "board_id": reg.get("board_id"),
        "ats_confidence": reg.get("source_confidence", 0.5),
        "careers_url": reg.get("source_url", ""),
        "structured_data_available": None,  # learned on first fetch
        "sitemap_available": None,
        "feed_available": None,
        "javascript_required": False,
        "browser_required": False,
        "extraction_strategy": (adapter or {})
        .get("adapter_json", {})
        .get("strategy", "unknown"),
        "extraction_version": (adapter or {}).get("version", 0),
        "historical_success_rate": (health.get("ok_2xx", 0) / total) if total else None,
        "field_completeness": None,
        "average_latency_ms": health.get("avg_latency_ms"),
        "browser_escalation_rate": None,
        "source_health": reg.get("source_health", health.get("status", "HEALTHY")),
        "last_success": reg.get("last_success"),
        "last_failure": reg.get("last_failure"),
        "last_verified_at": reg.get("last_checked"),
        "consecutive_failures": reg.get("consecutive_failures", 0),
    }


def record_outcome(
    profile: dict,
    *,
    ok: bool,
    latency_ms: int = 0,
    method: str = "http",
    fields_complete: float | None = None,
    escalated_to_browser: bool = False,
) -> dict:
    """Fold one fetch outcome back into the profile (§25/§35 learning signal)."""
    p = dict(profile)
    p["last_success" if ok else "last_failure"] = "now"
    p["consecutive_failures"] = 0 if ok else p.get("consecutive_failures", 0) + 1
    if p["consecutive_failures"] >= 5:
        p["source_health"] = "PAUSED"
    elif p["consecutive_failures"] >= 2:
        p["source_health"] = "DEGRADED"
    elif ok:
        p["source_health"] = "HEALTHY"
    if latency_ms:
        prev = p.get("average_latency_ms")
        p["average_latency_ms"] = (
            latency_ms if prev is None else int((prev + latency_ms) / 2)
        )
    if fields_complete is not None:
        p["field_completeness"] = round(fields_complete, 3)
    if escalated_to_browser:
        p["browser_required"] = True
    p["last_method"] = method
    return p


def pick_method(profile: dict, *, freshness_urgent: bool = False) -> list[str]:
    """Router input builder: profile -> ordered methods via the existing router."""
    from .router import route

    source = {
        "ats_type": profile.get("ats_type", "unknown"),
        "ats_board_token": profile.get("board_id"),
        "source_health": profile.get("source_health", "HEALTHY"),
        "consecutive_failures": profile.get("consecutive_failures", 0),
    }
    signals = {
        "javascript_required": bool(profile.get("javascript_required")),
        "freshness": "urgent" if freshness_urgent else "normal",
    }
    return route(source, signals)
