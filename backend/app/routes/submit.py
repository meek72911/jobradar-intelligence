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


def find_success_receipt(sb, app_id: str):
    """Canonical idempotency check: a prior ok receipt means already submitted."""
    existing = (
        sb.table("receipts").select("*").eq("application_id", app_id).execute().data
        or []
    )
    if isinstance(existing, dict):
        existing = [existing]
    for receipt in existing:
        fields = receipt.get("fields_json") or {}
        ok_flag = receipt.get("ok") if "ok" in receipt else fields.get("ok")
        if ok_flag:
            return receipt
    return None


def write_receipt_and_mark(sb, app: dict, ats: str, ok: bool, attempts: list):
    receipt = (
        sb.table("receipts")
        .insert(
            {
                "user_id": app["user_id"],
                "application_id": app["id"],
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
    return receipt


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
    existing = find_success_receipt(sb, app_id)
    if existing:
        return {"ok": True, "duplicate": True, "receipt": existing, "attempts": []}
    ats = ((app.get("postings") or {}).get("companies") or {}).get("ats_type", "")
    job_url = (app.get("postings") or {}).get("url", "")
    answers = {
        **(app.get("intended_answers_json") or {}),
        **(body.get("answers") or {}),
    }
    ok, attempts = await dispatch_submit(
        ats, job_url, answers, body.get("resume_path", "")
    )
    receipt = write_receipt_and_mark(sb, app, ats, ok, attempts)
    log.info(f"submit {app_id} ats={ats} ok={ok}")
    return {"ok": ok, "receipt": receipt, "attempts": attempts}
