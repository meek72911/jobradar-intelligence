from __future__ import annotations

from datetime import date

import httpx

from ..core.logging import log
from ..core.supabase import supabase
from ..lib.rate_limit import throttle
from ..lib.retry import with_retry

# PRD 11: start heuristic — fresh posting window + small team or recent funding.
FRESH_DAYS = 7
SMALL_TEAM = 200
RECENT_FUNDING_DAYS = 180


def _as_team_size(value) -> int | None:
    try:
        return int(value) if value is not None and not isinstance(value, bool) else None
    except (TypeError, ValueError):
        return None


def is_low_competition(co: dict, today: date | None = None) -> bool:
    """Pure: team_size < 200 OR funded within 180d. Freshness scored at posting level."""
    from datetime import datetime, timezone

    today = today or datetime.now(timezone.utc).date()
    size = _as_team_size(co.get("team_size"))
    if size is not None and size < SMALL_TEAM:
        return True
    fd = co.get("funding_date")
    if fd:
        try:
            fdate = date.fromisoformat(str(fd)[:10])
            if (today - fdate).days <= RECENT_FUNDING_DAYS:
                return True
        except ValueError:
            pass
    return False


def normalize_company(name: str, careers_url: str, ats_type: str, **extra) -> dict:
    return {
        "name": name.strip(),
        "careers_url": careers_url,
        "ats_type": ats_type,
        **extra,
    }


async def fetch_yc_batch(client: httpx.AsyncClient, batch: str) -> list[dict]:
    """Best-effort YC directory pull. Returns normalized companies (may be empty on layout change)."""
    await throttle("ycombinator.com")
    try:
        r = await client.get(
            f"https://www.ycombinator.com/companies?batch={batch}",
            headers={"User-Agent": "Mozilla/5.0 job-agent/1.0"},
        )
        r.raise_for_status()
        # YC embeds JSON in __NEXT_DATA__; parse defensively.
        import json
        import re

        m = re.search(
            r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
            r.text,
            re.DOTALL,
        )
        if not m:
            return []
        data = json.loads(m.group(1))
        out = []
        for co in data.get("props", {}).get("pageProps", {}).get("companies", []) or []:
            out.append(
                normalize_company(
                    co.get("name", "unknown"),
                    f"https://www.ycombinator.com/companies/{co.get('slug', '')}",
                    "unknown",
                    team_size=co.get("team_size"),
                    batch=batch,
                    source="yc",
                )
            )
        return out
    except Exception as e:
        log.warning(f"yc fetch failed batch={batch}: {e}")
        return []


async def run_sourcing(batches: list[str] | None = None):
    """Shared/global: pull candidate companies, keep low-competition ones. Amortized across users."""
    sb = supabase()
    batches = batches or ["W26", "S25"]
    found: list[dict] = []
    async with httpx.AsyncClient(timeout=30) as client:
        for b in batches:
            found.extend(
                await with_retry(
                    lambda b=b: fetch_yc_batch(client, b), label=f"sourcing/yc/{b}"
                )
            )
    kept = [c for c in found if is_low_competition(c)]
    for c in kept:
        try:
            sb.table("companies").upsert(c, on_conflict="name").execute()
        except Exception as e:
            log.warning(f"sourcing upsert failed {c.get('name')}: {e}")
    log.info(f"sourcing done found={len(found)} kept={len(kept)}")
    return {"found": len(found), "kept": len(kept)}
