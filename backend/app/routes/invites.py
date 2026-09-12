"""Phase 5 invite-only access. Schema needed no migration: user_id + RLS already isolate."""

import secrets

from fastapi import APIRouter, Depends, HTTPException

from ..core.auth import current_user_id
from ..core.supabase import supabase

router = APIRouter()


@router.post("/invites/create")
async def create_invite(body: dict, uid: str = Depends(current_user_id)):
    sb = supabase()
    email = (body.get("email") or "").strip().lower()
    if "@" not in email:
        raise HTTPException(400, "valid email required")
    token = secrets.token_urlsafe(24)
    row = (
        sb.table("invites")
        .upsert(
            {"email": email, "token": token, "status": "pending", "created_by": uid},
            on_conflict="email",
        )
        .execute()
        .data[0]
    )
    return {"email": row["email"], "token": row["token"], "status": "pending"}


@router.post("/invites/accept")
async def accept_invite(body: dict):
    sb = supabase()
    inv = (
        sb.table("invites")
        .select("*")
        .eq("token", body.get("token", ""))
        .execute()
        .data
    )
    if not inv:
        raise HTTPException(404, "invalid invite token")
    inv = inv[0]
    if inv["status"] != "pending":
        raise HTTPException(400, "invite already used")
    sb.table("profiles").upsert(
        {
            "user_id": body["user_id"],
            "target_roles": body.get("target_roles", []),
            "locations": body.get("locations", []),
        },
        on_conflict="user_id",
    ).execute()
    sb.table("invites").update({"status": "accepted"}).eq(
        "email", inv["email"]
    ).execute()
    return {"email": inv["email"], "user_id": body["user_id"], "status": "accepted"}
