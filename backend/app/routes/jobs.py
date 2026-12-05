from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from secrets import compare_digest
from time import monotonic

from fastapi import APIRouter, Depends, Header, HTTPException

from ..core.auth import current_user_id, require_user
from ..core.config import settings
from ..core.logging import log
from ..core.supabase import supabase
from ..workers.direct_careers import scan_employer_careers
from ..workers.matching import run_matching
from ..workers.rolling_discovery import discover_employers

router = APIRouter()
_scans: OrderedDict[str, dict] = OrderedDict()
_scan_task: asyncio.Task | None = None
_scan_owner: str | None = None
_next_scan_at = 0.0
_SUBSCRIPTIONS = "job_scan_subscriptions"
# Leave headroom for network latency between the quarter-hour scheduler ticks.
_SCAN_INTERVAL = timedelta(minutes=12)
_HISTORY = "job_scan_history"


def _schedule(user_id: str) -> str:
    due = (datetime.now(timezone.utc) + _SCAN_INTERVAL).isoformat()
    supabase().table(_SUBSCRIPTIONS).upsert(
        {"user_id": user_id, "next_scan_at": due}, on_conflict="user_id"
    ).execute()
    return due


async def _scan_jobs(user_id: str, scan: dict) -> None:
    try:
        async with asyncio.timeout(90):

            async def discovery():
                if not settings.job_scan_scheduler_token:
                    return {}
                try:
                    rows = (
                        supabase()
                        .table("profiles")
                        .select(
                            "target_roles,seniority,location,locations,work_authorization"
                        )
                        .eq("user_id", user_id)
                        .limit(1)
                        .execute()
                        .data
                    )
                    return await discover_employers(rows[0] if rows else {})
                except Exception as exc:
                    log.warning("Employer discovery failed: %s", type(exc).__name__)
                    return {
                        "discovery_failed": True,
                        "events": [
                            {
                                "message": "Employer discovery failed; saved matches are still available."
                            }
                        ],
                    }

            report, found = await asyncio.gather(scan_employer_careers(), discovery())
            scan["events"].extend(report.get("events", []))
            scan["events"].extend(found.pop("events", []))
            scan.update(
                sources_checked=report["sources_ok"],
                sources_total=report["sources"],
                jobs_verified=report["jobs"] + found.get("discovered_jobs", 0),
                **found,
            )
            if not report["sources_ok"] and not (
                scan.get("careers_found") or scan.get("discovered_jobs")
            ):
                scan["status"] = "failed"
                return
            scan["events"].append(
                {"message": "Ranking verified roles against your profile"}
            )
            matches = await run_matching(user_id)
            scan.update(
                status="complete"
                if report["status"] == "ok" and not scan.get("discovery_failed")
                else "partial",
                matches=matches["matched"],
            )
            if settings.job_scan_scheduler_token:
                try:
                    new = (
                        supabase()
                        .table("matches")
                        .select("id", count="exact", head=True)
                        .eq("user_id", user_id)
                        .gte("created_at", scan["started_at"])
                        .execute()
                    )
                    scan["new_matches"] = new.count
                except Exception as exc:
                    log.warning("New match count unavailable: %s", type(exc).__name__)
            scan["events"].append(
                {"message": f"Shortlist updated · {matches['matched']} matches"}
            )
    except asyncio.CancelledError:
        scan["status"] = "stopped"
        raise
    except Exception as exc:
        log.warning("Job scan failed: %s", type(exc).__name__)
        scan["status"] = "failed"
        scan["events"].append({"message": "Scan could not finish"})
    finally:
        scan["finished_at"] = datetime.now(timezone.utc).isoformat()
        if settings.job_scan_scheduler_token:
            try:
                supabase().table(_HISTORY).upsert(
                    {
                        "user_id": user_id,
                        "started_at": scan["started_at"],
                        "report": scan,
                    }
                ).execute()
            except Exception as exc:
                log.warning("Could not save scan history: %s", type(exc).__name__)
        if "next_scan_at" in scan and scan["status"] != "stopped":
            try:
                supabase().table(_SUBSCRIPTIONS).update({"last_scan": scan}).eq(
                    "user_id", user_id
                ).eq("next_scan_at", scan["next_scan_at"]).execute()
            except Exception as exc:
                log.warning("Could not save scan status: %s", type(exc).__name__)


@router.get("/job-scan")
async def job_scan(uid: str = Depends(current_user_id)) -> dict:
    if not settings.job_scan_scheduler_token:
        return _scans.get(uid, {"status": "idle"})
    rows = (
        supabase()
        .table(_SUBSCRIPTIONS)
        .select("next_scan_at,last_scan")
        .eq("user_id", uid)
        .limit(1)
        .execute()
        .data
    )
    if not rows:
        return {"status": "stopped"}
    subscription = rows[0]
    current = _scans.get(uid)
    result = (
        current
        if current and current.get("next_scan_at") == subscription["next_scan_at"]
        else subscription.get("last_scan")
    )
    return {
        **(result or {"status": "idle"}),
        "auto_scan": True,
        "next_scan_at": subscription["next_scan_at"],
    }


@router.get("/job-scan/logs")
async def job_scan_logs(uid: str = Depends(current_user_id)) -> list[dict]:
    if not settings.job_scan_scheduler_token:
        return []
    rows = (
        supabase()
        .table(_HISTORY)
        .select("report")
        .eq("user_id", uid)
        .order("started_at", desc=True)
        .limit(8)
        .execute()
        .data
    )
    return [row["report"] for row in rows or []]


@router.post("/job-scan", status_code=202)
async def start_job_scan(uid: str = Depends(current_user_id)) -> dict:
    return _start_scan(uid)


def _start_scan(uid: str) -> dict:
    global _scan_task, _scan_owner, _next_scan_at
    if _scan_task is not None and not _scan_task.done():
        if uid == _scan_owner:
            return _scans[uid]
        raise HTTPException(409, "A scan is already running. Try again shortly.")
    now = monotonic()
    if now < _next_scan_at:
        raise HTTPException(429, "Wait a minute between scans.")
    scan = {
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "events": [
            {"message": "Checking known careers pages and looking for more employers"}
        ],
    }
    if settings.job_scan_scheduler_token:
        scan.update(auto_scan=True, next_scan_at=_schedule(uid))
    _next_scan_at = now + 60
    _scans[uid] = scan
    _scans.move_to_end(uid)
    if len(_scans) > 64:
        _scans.popitem(last=False)
    _scan_owner = uid
    _scan_task = asyncio.create_task(_scan_jobs(uid, scan))
    return scan


@router.delete("/job-scan")
async def stop_job_scan(uid: str = Depends(current_user_id)) -> dict:
    scan = _scans.get(uid)
    if settings.job_scan_scheduler_token:
        supabase().table(_SUBSCRIPTIONS).delete().eq("user_id", uid).execute()
        if scan is None:
            return {"status": "stopped"}
    if scan is None:
        return {"status": "idle"}
    if uid == _scan_owner and _scan_task is not None and not _scan_task.done():
        _scan_task.cancel()
        scan.update(
            status="stopped", finished_at=datetime.now(timezone.utc).isoformat()
        )
    return {**scan, "status": "stopped", "auto_scan": False, "next_scan_at": None}


@router.post("/job-scan/kick")
async def kick_job_scan(x_job_scan_token: str = Header(default="")) -> dict:
    token = settings.job_scan_scheduler_token
    if not token or not compare_digest(x_job_scan_token.encode(), token.encode()):
        raise HTTPException(401, "Invalid scheduler credential")
    if (
        _scan_task is not None and not _scan_task.done()
    ) or monotonic() < _next_scan_at:
        return {"status": "busy"}
    due = (
        supabase()
        .table(_SUBSCRIPTIONS)
        .select("user_id")
        .lte("next_scan_at", datetime.now(timezone.utc).isoformat())
        .order("next_scan_at")
        .limit(1)
        .execute()
        .data
    )
    if not due:
        return {"status": "idle"}
    _start_scan(due[0]["user_id"])
    return {"status": "started"}


@router.post("/sourcing/run")
@router.post("/discovery/run/greenhouse")
@router.post("/discovery/run/lever")
@router.post("/discovery/run/ashby")
@router.post("/discovery/run/workday")
@router.post("/discovery/harvest-forms")
async def retired_board_source(uid: str = Depends(current_user_id)):
    raise HTTPException(
        410, "Only direct employer careers pages are used for new jobs."
    )


@router.post("/matching/run/{user_id}")
async def matching_run(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    await run_matching(user_id)
    return {"ok": True, "user_id": user_id}
