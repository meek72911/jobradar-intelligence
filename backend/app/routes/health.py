from fastapi import APIRouter

from ..core.supabase import supabase

router = APIRouter()


@router.get("/health")
async def health():
    return {"ok": True}


@router.get("/health/adapters")
async def adapters():
    sb = supabase()
    return (
        sb.table("company_form_maps")
        .select("ats_type, last_successful_run")
        .execute()
        .data
    )
