"""Phase 2 submit dispatch. Server-side approval-gate enforcement: unapproved apps CANNOT submit."""

from fastapi import APIRouter, Depends, HTTPException

from ..adapters import ashby, greenhouse, lever, workday
from ..core.auth import current_user_id, require_user
from ..core.logging import log
from ..core.supabase import single_or_none, supabase

router = APIRouter()

APPLICATION_SUBMIT_SELECT = "*, postings(url, verification, companies(ats_type))"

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
        if receipt.get("method") == "manual" or ok_flag:
            return receipt
    return None


def posting_expired(app: dict) -> bool:
    return (app.get("postings") or {}).get("verification") == "EXPIRED"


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
    app = single_or_none(
        sb.table("applications").select(APPLICATION_SUBMIT_SELECT).eq("id", app_id)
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
    if posting_expired(app):
        raise HTTPException(409, "posting expired")
    posting = app.get("postings") or {}
    ats = (posting.get("companies") or {}).get("ats_type", "")
    job_url = posting.get("url", "")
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
