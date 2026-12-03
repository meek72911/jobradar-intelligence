"""Refresh a first-party startup signal feed; capture leads, never publish jobs."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from uuid import NAMESPACE_URL, uuid4, uuid5

from ..core.config import settings
from ..core.supabase import supabase
from .company_discovery import SOURCE_URL, fetch_company_discovery

KIND = "company_signal_refresh"
POLL_PERIOD = timedelta(hours=24)
SIGNAL_AGE = timedelta(days=180)
EVENT_KIND = "startup_signal_needs_verification"


def _last_run(db, *, successful=False):
    query = (
        db.table("discovery_runs")
        .select("started_at,stats_json")
        .eq("stats_json->>kind", KIND)
        .eq("stats_json->>source_url", SOURCE_URL)
    )
    if successful:
        query = query.eq("stats_json->>status", "ok")
    rows = query.order("started_at", desc=True).limit(1).execute().data or []
    return rows[0] if rows else None


def _within_window(item: dict, now: date) -> bool:
    event_date = date.fromisoformat(item["event_date"])
    return now - SIGNAL_AGE <= event_date <= now


def refresh_company_signals(
    db=None,
    *,
    fetch: Callable = fetch_company_discovery,
    now: datetime | None = None,
) -> dict:
    now = now or datetime.now(timezone.utc)
    stats = {"kind": KIND, "source_url": SOURCE_URL}
    if db is not None and (previous := _last_run(db)):
        started = datetime.fromisoformat(previous["started_at"].replace("Z", "+00:00"))
        if started + POLL_PERIOD > now:
            return {**stats, "status": "not_due"}

    last_ok = _last_run(db, successful=True) if db is not None else None
    state = (last_ok or {}).get("stats_json", {})
    run_id = str(uuid4())
    if db is not None:
        db.table("discovery_runs").insert(
            {
                "id": run_id,
                "started_at": now.isoformat(),
                "stats_json": {**stats, "status": "running"},
            }
        ).execute()

    try:
        result = fetch(
            previous_etag=state.get("etag"),
            previous_fingerprint=state.get("fingerprint"),
        )
        if result["source_url"] != SOURCE_URL or result["status"] not in {
            "changed",
            "unchanged",
        }:
            raise ValueError("unexpected source snapshot")
        candidates = [c for c in result["candidates"] if _within_window(c, now.date())]
        rows = [
            {
                "id": str(
                    uuid5(NAMESPACE_URL, f"jobradar:{SOURCE_URL}:{c['evidence_id']}")
                ),
                "run_id": run_id,
                "event_type": EVENT_KIND,
                "ref_id": c["evidence_id"],
                "detail_json": c,
            }
            for c in candidates
        ]
        new_count = 0
        if db is not None and rows:
            inserted = (
                db.table("discovery_events")
                .upsert(rows, on_conflict="id", ignore_duplicates=True)
                .execute()
            )
            new_count = len(inserted.data or [])
        stats.update(
            status="ok",
            snapshot=result["status"],
            etag=result.get("etag"),
            fingerprint=result.get("fingerprint"),
            observed_signals=len(candidates),
            new_signals=new_count,
        )
    except Exception as exc:
        stats.update(status="failed", error=type(exc).__name__)

    if db is not None:
        db.table("discovery_runs").update(
            {"finished_at": datetime.now(timezone.utc).isoformat(), "stats_json": stats}
        ).eq("id", run_id).execute()
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expect-supabase-url")
    args = parser.parse_args(argv)
    if args.apply and (
        not args.expect_supabase_url
        or args.expect_supabase_url.rstrip("/") != settings.supabase_url.rstrip("/")
        or not settings.supabase_service_key.strip()
    ):
        parser.error(
            "--apply requires a service key and the exact expected Supabase URL"
        )
    stats = refresh_company_signals(supabase() if args.apply else None)
    print(
        json.dumps({"mode": "apply" if args.apply else "dry-run", **stats}), flush=True
    )
    return 0 if stats["status"] in {"ok", "not_due"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
