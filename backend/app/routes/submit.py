"""Phase 2 submit dispatch. Server-side approval-gate enforcement: unapproved apps CANNOT submit."""

from fastapi import APIRouter, Depends, HTTPException

from ..adapters import ashby, greenhouse, lever, workday
from ..core.auth import current_user_id, require_user
from ..core.logging import log
from ..core.supabase import supabase

router = APIRouter()

ADAPTERS = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "workday": workday,
}


async def dispatch_submit(ats: str, job_url: str, answers: dict, resume_path: str = ""):
    mod = ADAPTERS.get(ats)
    if not mod:
        raise HTTPException(400, f"no adapter for ats={ats}")
    return await mod.submit(job_url, answers, resume_path)


@router.post("/applications/{app_id}/submit")
async def submit_application(
    app_id: str, body: dict = {}, uid: str = Depends(current_user_id)
):
    sb = supabase()
    app = (
        sb.table("applications")
        .select("*, postings(url, companies(ats_type))")
        .eq("id", app_id)
        .single()
        .execute()
        .data
    )
    if not app:
        raise HTTPException(404, "application not found")
    require_user(app["user_id"], uid)
    if app.get("approval_state") != "approved":
        raise HTTPException(
            403, "approval gate: application must be approved before submit"
        )
    ats = ((app.get("postings") or {}).get("companies") or {}).get("ats_type", "")
    job_url = (app.get("postings") or {}).get("url", "")
    answers = {
        **(app.get("intended_answers_json") or {}),
        **(body.get("answers") or {}),
    }
    ok, attempts = await dispatch_submit(
        ats, job_url, answers, body.get("resume_path", "")
    )
    receipt = (
        sb.table("receipts")
        .insert(
            {
                "user_id": app["user_id"],
                "application_id": app_id,
                "method": "playwright",
                "fields_json": {"ats": ats, "ok": ok},
                "attempt_logs_json": attempts,
            }
        )
        .execute()
        .data[0]
    )
    if ok:
        sb.table("matches").update({"status": "applied"}).eq(
            "user_id", app["user_id"]
        ).eq("posting_id", app["posting_id"]).execute()
    log.info(f"submit {app_id} ats={ats} ok={ok}")
    return {"ok": ok, "receipt": receipt, "attempts": attempts}
