"""Phase 3 inbox route. Returns a SUGGESTED status; client confirms before any transition."""

from fastapi import APIRouter, Depends, HTTPException

from ..core.auth import current_user_id, require_user
from ..core.supabase import supabase
from ..lib.evidence import extract_verification
from ..lib.inbox import parse_status

router = APIRouter()


@router.post("/inbox/parse")
async def inbox_parse(body: dict, uid: str = Depends(current_user_id)):
    sb = supabase()
    subject, snippet = body.get("subject", ""), body.get("snippet", "")
    suggestion = parse_status(subject, snippet)
    verification = extract_verification(subject, snippet)
    row = None
    app_id = body.get("application_id")
    if app_id:
        app = (
            sb.table("applications")
            .select("user_id")
            .eq("id", app_id)
            .single()
            .execute()
            .data
        )
        if not app:
            raise HTTPException(404, "application not found")
        require_user(app["user_id"], uid)
        row = (
            sb.table("status_updates")
            .insert(
                {
                    "user_id": app["user_id"],
                    "application_id": app_id,
                    "source_email": body.get("from", ""),
                    "parsed_status": suggestion["status"],
                    "raw_snippet": snippet[:500],
                }
            )
            .execute()
            .data[0]
        )
    return {
        "suggestion": suggestion,
        "verification": verification,
        "stored": row,
        "confirmed": False,
    }
