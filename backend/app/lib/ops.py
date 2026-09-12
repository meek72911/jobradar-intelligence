"""Ops helpers (Phase 8/10): stale-adapter detection over company_form_maps rows."""

from __future__ import annotations

from datetime import datetime, timezone

STALE_DAYS = 7


def stale_adapters(
    rows: list[dict], days: int = STALE_DAYS, now: datetime | None = None
) -> list[dict]:
    """Pure: rows with last_successful_run older than `days` (or never) are stale."""
    from datetime import datetime as dt

    now = now or datetime.now(timezone.utc)
    stale = []
    for r in rows:
        raw = r.get("last_successful_run")
        if not raw:
            stale.append({**r, "stale_reason": "never ran"})
            continue
        try:
            ts = dt.fromisoformat(str(raw).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if (now - ts).days > days:
                stale.append({**r, "stale_reason": f"last run {(now - ts).days}d ago"})
        except ValueError:
            stale.append({**r, "stale_reason": "unparseable timestamp"})
    return stale
