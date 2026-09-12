"""Method router: deterministic, pure ordering + cost estimates."""

from __future__ import annotations

from typing import Any

METHOD_ORDER = ["ats", "http", "sitemap", "structured", "browser", "external", "human"]

COST_TABLE = {
    "ats": 1,
    "http": 1,
    "sitemap": 1,
    "structured": 2,
    "browser": 50,
    "external": 200,
    "human": 0,
}


def _is_ats_known(source: dict[str, Any], signals: dict[str, Any]) -> bool:
    ats_type = source.get("ats_type", signals.get("ats_type"))
    board = (
        source.get("ats_board_token", source.get("board"))
        or signals.get("ats_board_token", signals.get("board"))
        or signals.get("token", signals.get("token_or_board"))
        or source.get("token", source.get("token_or_board"))
    )
    if ats_type is None:
        return False
    if str(ats_type).strip().lower() in ("", "unknown", "none"):
        return False
    return board is not None and str(board).strip() not in ("", "None")


def _fail_count(source: dict[str, Any], signals: dict[str, Any]) -> int:
    best = 0
    for bag in (source, signals):
        try:
            val = int(bag.get("consecutive_failures", 0) or 0)
        except (TypeError, ValueError):
            continue
        best = max(best, val)
    return best


def _is_cheap_history(source: dict[str, Any], signals: dict[str, Any]) -> bool:
    for bag in (signals, source):
        if bag.get("cheap_history") is True or bag.get("cheap") is True:
            return True
    for bag in (signals, source):
        hist = bag.get("history")
        if isinstance(hist, dict):
            avg = hist.get("avg_cost")
            if isinstance(avg, (int, float)) and avg <= 1:
                return True
    return False


def route(source: dict[str, Any], signals: dict[str, Any]) -> list[str]:
    """Return the attempt order for a source. Pure and deterministic.

    Rules (in application order):
    - PAUSED health -> ["human"] only (terminal request state).
    - ATS known + board present -> "ats" first; otherwise "ats" removed.
    - javascript_required -> "browser" above "http" but after "ats"/"structured".
    - consecutive_failures >= 2 -> demote "browser" below "structured"
      (to just before "external"; overrides the JS boost).
    - freshness urgent + cheap history -> keep "http" first (second only
      to "ats" when ATS is usable).
    """
    src = dict(source or {})
    sig = dict(signals or {})
    health = src.get("source_health", sig.get("source_health"))
    if health == "PAUSED":
        return ["human"]

    methods = list(METHOD_ORDER)

    if _is_ats_known(src, sig):
        methods = ["ats"] + [m for m in methods if m != "ats"]
    else:
        methods = [m for m in methods if m != "ats"]

    if sig.get("javascript_required") is True and "browser" in methods:
        has_http = "http" in methods
        methods = [m for m in methods if m not in ("browser", "http")]
        anchor = -1
        for key in ("ats", "structured"):
            if key in methods:
                anchor = max(anchor, methods.index(key))
        methods.insert(anchor + 1, "browser")
        if has_http:
            methods.insert(anchor + 2, "http")

    if _fail_count(src, sig) >= 2 and "browser" in methods:
        methods = [m for m in methods if m != "browser"]
        if "external" in methods:
            methods.insert(methods.index("external"), "browser")
        elif "human" in methods:
            methods.insert(methods.index("human"), "browser")
        else:
            methods.append("browser")

    freshness = sig.get("freshness", src.get("freshness"))
    if freshness == "urgent" and _is_cheap_history(src, sig) and "http" in methods:
        methods = [m for m in methods if m != "http"]
        if "ats" in methods:
            methods.insert(1, "http")
        else:
            methods.insert(0, "http")

    return methods


def estimate_cost(methods: list[str]) -> dict[str, Any]:
    """Map an attempt plan to {total, breakdown} via COST_TABLE."""
    breakdown = {m: COST_TABLE.get(m, 0) for m in (methods or [])}
    return {"total": sum(breakdown.values()), "breakdown": breakdown}
