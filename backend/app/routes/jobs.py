from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import datetime, timezone
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException

from ..core.auth import current_user_id, require_user
from ..core.logging import log
from ..workers.direct_careers import scan_employer_careers
from ..workers.matching import run_matching

router = APIRouter()
_scans: OrderedDict[str, dict] = OrderedDict()
_scan_task: asyncio.Task | None = None
_scan_owner: str | None = None
_next_scan_at = 0.0


async def _scan_jobs(user_id: str, scan: dict) -> None:
    try:
        async with asyncio.timeout(90):
            report = await scan_employer_careers()
            scan.update(
                sources_checked=report["sources_ok"],
                sources_total=report["sources"],
                jobs_verified=report["jobs"],
            )
            if not report["sources_ok"]:
                scan["status"] = "failed"
                return
            matches = await run_matching(user_id)
            scan.update(
                status="complete" if report["status"] == "ok" else "partial",
                matches=matches["matched"],
            )
    except asyncio.CancelledError:
        scan["status"] = "stopped"
        raise
    except Exception as exc:
        log.warning("Job scan failed: %s", type(exc).__name__)
        scan["status"] = "failed"
    finally:
        scan["finished_at"] = datetime.now(timezone.utc).isoformat()


@router.get("/job-scan")
async def job_scan(uid: str = Depends(current_user_id)) -> dict:
    return _scans.get(uid, {"status": "idle"})


@router.post("/job-scan", status_code=202)
async def start_job_scan(uid: str = Depends(current_user_id)) -> dict:
    global _scan_task, _scan_owner, _next_scan_at
    if _scan_task is not None and not _scan_task.done():
        if uid == _scan_owner:
            return _scans[uid]
        raise HTTPException(409, "A scan is already running. Try again shortly.")
    now = monotonic()
    if now < _next_scan_at:
        raise HTTPException(429, "Wait a minute between scans.")
    _next_scan_at = now + 60
    scan = {"status": "running", "started_at": datetime.now(timezone.utc).isoformat()}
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
    if scan is None:
        return {"status": "idle"}
    if uid == _scan_owner and _scan_task is not None and not _scan_task.done():
        _scan_task.cancel()
        scan.update(
            status="stopped", finished_at=datetime.now(timezone.utc).isoformat()
        )
    return scan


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
