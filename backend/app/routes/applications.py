from __future__ import annotations

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ValidationError

from ..core.auth import current_user_id, require_user
from ..core.supabase import single_or_none, supabase
from ..lib.fabcheck import check_tailored
from ..lib.openrouter import TailoringError, tailor
from ..workers.matching import direct_careers_posting, posting_eligible
from .submit import find_success_receipt

router = APIRouter()


class ApprovalPayload(BaseModel):
    resume_version: int
    answers: dict = Field(default_factory=dict)


def _match_or_404(sb, match_id: str, uid: str, *, columns: str = "*") -> dict:
    m = single_or_none(sb.table("matches").select(columns).eq("id", match_id))
    if not m:
        raise HTTPException(404, "match not found")
    require_user(m["user_id"], uid)
    return m


@router.post("/tailoring/run/{match_id}")
async def tailoring_run(match_id: str, uid: str = Depends(current_user_id)):
    sb = supabase()
    m = single_or_none(
        sb.table("matches").select("*, postings(jd_text)").eq("id", match_id)
    )
    if not m:
        raise HTTPException(404, "match not found")
    require_user(m["user_id"], uid)
    resumes = (
        sb.table("resumes")
        .select("*")
        .eq("user_id", m["user_id"])
        .order("version", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    if not resumes:
        raise HTTPException(404, "no resume on file — upload one first")
    resume = resumes[0]
    try:
        out = await tailor(
            resume["source_text"], (m["postings"] or {}).get("jd_text", "")
        )
    except TailoringError as e:
        raise HTTPException(503, f"tailoring unavailable: {e}")
    check = check_tailored(out, resume["source_text"])
    if not check["ok"]:
        raise HTTPException(
            422, f"tailoring blocked by fabrication check: {check['unsupported']}"
        )
    sb.table("matches").update(
        {"tailored_diff_json": {"diff": out, "fabcheck": check}}
    ).eq("id", match_id).execute()
    return {"diff": out, "fabcheck": check}


@router.post("/approvals/{match_id}/approve")
async def approve(
    match_id: str,
    resume_version: Optional[int] = None,
    answers: Optional[dict] = None,
    uid: str = Depends(current_user_id),
):
    """Accept the dashboard JSON payload or the legacy query version and flat answers."""
    answers = answers or {}
    if resume_version is None:
        try:
            payload = ApprovalPayload.model_validate(answers)
        except ValidationError as e:
            raise HTTPException(
                422, "Expected resume_version and an answers object"
            ) from e
        resume_version = payload.resume_version
        answers = payload.answers

    sb = supabase()
    m = _match_or_404(sb, match_id, uid, columns="*, postings(verification)")
    if (m.get("postings") or {}).get("verification") == "EXPIRED":
        raise HTTPException(409, "This posting is no longer open")
    app = (
        sb.table("applications")
        .insert(
            {
                "user_id": m["user_id"],
                "posting_id": m["posting_id"],
                "resume_version": resume_version,
                "intended_answers_json": answers,
                "approval_state": "approved",
            }
        )
        .execute()
        .data[0]
    )
    sb.table("matches").update({"status": "approved"}).eq("id", match_id).execute()
    return app


@router.post("/approvals/{match_id}/reject")
async def reject(match_id: str, uid: str = Depends(current_user_id)):
    sb = supabase()
    _match_or_404(sb, match_id, uid)
    sb.table("matches").update({"status": "rejected"}).eq("id", match_id).execute()
    return {"ok": True}


@router.post("/applications/{app_id}/receipt")
async def receipt(app_id: str, fields: dict = {}, uid: str = Depends(current_user_id)):
    """Manual-submit receipt (Phase 1). Phase 2 Playwright calls same table with method=playwright."""
    sb = supabase()
    app = single_or_none(sb.table("applications").select("*").eq("id", app_id))
    if not app:
        raise HTTPException(404, "application not found")
    require_user(app["user_id"], uid)
    if app.get("approval_state") != "approved":
        raise HTTPException(
            403, "application must be approved before recording a receipt"
        )
    r = find_success_receipt(sb, app_id)
    if not r:
        r = (
            sb.table("receipts")
            .upsert(
                {
                    "user_id": app["user_id"],
                    "application_id": app_id,
                    "method": "manual",
                    "fields_json": {**fields, "ok": True},
                },
                on_conflict="application_id",
            )
            .execute()
            .data[0]
        )
    sb.table("matches").update({"status": "applied"}).eq("user_id", app["user_id"]).eq(
        "posting_id", app["posting_id"]
    ).execute()
    return r


@router.get("/feed/{user_id}")
async def feed(
    user_id: str,
    uid: str = Depends(current_user_id),
    limit: Annotated[int, Query(ge=1, le=300)] = 50,
    compact: bool = False,
):
    require_user(user_id, uid)
    sb = supabase()
    profile = (
        single_or_none(
            sb.table("profiles")
            .select("location,locations,work_authorization,target_roles,seniority")
            .eq("user_id", user_id)
        )
        or {}
    )
    matches = []
    offset = 0
    page_size = 100
    while len(matches) < limit:
        page = (
            sb.table("matches")
            .select("*, postings!inner(*, companies(*))")
            .eq("user_id", user_id)
            .order("score", desc=True)
            .order("id")
            .range(offset, offset + page_size - 1)
            .execute()
            .data
            or []
        )
        matches.extend(
            row
            for row in page
            if direct_careers_posting(row.get("postings") or {})
            and posting_eligible(row.get("postings") or {}, profile)
        )
        if len(page) < page_size:
            break
        offset += page_size
    out = matches[:limit]
    if compact:
        return [
            {
                **row,
                "postings": {
                    k: v for k, v in row["postings"].items() if k != "jd_text"
                },
            }
            for row in out
        ]
    return out


@router.get("/matches/{match_id}")
async def get_match(match_id: str, uid: str = Depends(current_user_id)):
    """Instant-diff UX: review page loads a pre-tailored diff with zero LLM wait."""
    sb = supabase()
    m = single_or_none(
        sb.table("matches").select("*, postings(*, companies(*))").eq("id", match_id)
    )
    if not m:
        raise HTTPException(404, "match not found")
    require_user(m["user_id"], uid)
    return m


ALLOWED_MATCH_STATUS = {"pending", "saved", "watch", "skipped", "approved", "rejected"}


@router.patch("/matches/{match_id}")
async def set_match_status(
    match_id: str, body: dict, uid: str = Depends(current_user_id)
):
    """Feed triage: save/watch/skip (+ why-not reason). Approved/applied flow via gate/submit only."""
    status = (body.get("status") or "").strip()
    if status not in ALLOWED_MATCH_STATUS:
        raise HTTPException(
            400, f"status must be one of {sorted(ALLOWED_MATCH_STATUS)}"
        )
    sb = supabase()
    m = _match_or_404(sb, match_id, uid)
    patch: dict = {"status": status}
    if status == "skipped" and body.get("reason"):
        reasons = dict(m.get("reasons_json") or {})
        reasons["skip_reason"] = str(body["reason"])[:300]
        patch["reasons_json"] = reasons
    sb.table("matches").update(patch).eq("id", match_id).execute()
    return {"ok": True, "status": status}


@router.get("/tracker/{user_id}")
async def tracker(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    sb = supabase()
    return (
        sb.table("receipts")
        .select("*, applications(*, postings(*, companies(*)))")
        .eq("user_id", user_id)
        .order("submitted_at", desc=True)
        .execute()
        .data
    )
