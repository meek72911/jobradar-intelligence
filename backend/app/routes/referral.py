"""Phase 4 referral routes: store passive signals, save manual drafts."""

from fastapi import APIRouter, Depends

from ..core.auth import current_user_id, require_user
from ..core.supabase import supabase
from ..lib.referral import draft_referral_request, extract_signals

router = APIRouter()


@router.post("/referrals/scan")
async def scan(body: dict, uid: str = Depends(current_user_id)):
    sb = supabase()
    signals = extract_signals(body.get("posts", []))
    stored = 0
    for s in signals:
        if s["posting_id"]:
            sb.table("referral_signals").insert(s).execute()
            stored += 1
    return {"found": len(signals), "stored": stored}


@router.post("/referrals/draft")
async def draft(body: dict, uid: str = Depends(current_user_id)):
    sb = supabase()
    require_user(body.get("user_id", ""), uid)
    text = draft_referral_request(
        body.get("name", "there"), body.get("role", "this role"), body.get("facts", [])
    )
    row = (
        sb.table("referral_drafts")
        .insert(
            {
                "user_id": body["user_id"],
                "posting_id": body.get("posting_id"),
                "draft_text": text,
                "approved": False,
            }
        )
        .execute()
        .data[0]
    )
    return {**row, "note": "draft only — copy and send manually, nothing auto-sends"}
