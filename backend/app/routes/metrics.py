"""Lane B: the one metric — invites per 100 apps — plus pre-tailor trigger."""

from fastapi import APIRouter, Depends

from ..core.auth import current_user_id, require_user
from ..core.supabase import supabase
from ..workers.tailoring import pretailor_pending

router = APIRouter()


@router.get("/metrics/interviews/{user_id}")
async def interview_metric(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    sb = supabase()
    receipts = (
        sb.table("receipts").select("id").eq("user_id", user_id).execute().data or []
    )
    updates = (
        sb.table("status_updates")
        .select("parsed_status")
        .eq("user_id", user_id)
        .execute()
        .data
        or []
    )
    interviews = sum(
        1
        for u in updates
        if (u.get("parsed_status") or "").lower().startswith("interview")
    )
    offers = sum(
        1 for u in updates if (u.get("parsed_status") or "").lower().startswith("offer")
    )
    applied = len(receipts)
    return {
        "applied": applied,
        "interviews": interviews,
        "offers": offers,
        "invites_per_100": round(100 * interviews / applied, 1) if applied else 0.0,
    }


@router.post("/tailoring/pretailor/{user_id}")
async def pretailor(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    return await pretailor_pending(user_id)


@router.get("/metrics/funnel/{user_id}")
async def funnel(user_id: str, uid: str = Depends(current_user_id)):
    """Tracker funnel (plan items 43-45): discovered -> matches -> tailored ->
    approved -> submitted -> interviews -> offer. Computed in Python so the
    shape is identical on Supabase and on test doubles."""
    require_user(user_id, uid)
    sb = supabase()
    matches = (
        sb.table("matches")
        .select("status,tailored_diff_json")
        .eq("user_id", user_id)
        .limit(1000)
        .execute()
        .data
        or []
    )
    receipts = (
        sb.table("receipts").select("id").eq("user_id", user_id).execute().data or []
    )
    updates = (
        sb.table("status_updates")
        .select("parsed_status")
        .eq("user_id", user_id)
        .execute()
        .data
        or []
    )
    by_status: dict[str, int] = {}
    tailored = 0
    for m in matches:
        by_status[m.get("status", "pending")] = (
            by_status.get(m.get("status", "pending"), 0) + 1
        )
        if m.get("tailored_diff_json"):
            tailored += 1
    interviews = sum(
        1
        for u in updates
        if (u.get("parsed_status") or "").lower().startswith("interview")
    )
    offers = sum(
        1 for u in updates if (u.get("parsed_status") or "").lower().startswith("offer")
    )
    submitted = len(receipts)
    return {
        "matches": len(matches),
        "tailored": tailored,
        "approved": by_status.get("approved", 0),
        "submitted": submitted,
        "interviews": interviews,
        "offers": offers,
        "invites_per_100": round(100 * interviews / submitted, 1) if submitted else 0.0,
        "submission_success": round(100 * submitted / by_status.get("approved", 0), 1)
        if by_status.get("approved")
        else 0.0,
    }
