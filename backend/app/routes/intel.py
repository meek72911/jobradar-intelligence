"""P5 routes: morning brief, company watchlist, outcome analytics."""

from fastapi import APIRouter, Depends, HTTPException

from ..core.auth import current_user_id, require_user
from ..core.supabase import single_or_none, supabase
from ..lib.opportunity import morning_brief
from ..lib.outcome import personal_ranking, source_effectiveness
from ..workers.matching import direct_careers_posting, posting_eligible

router = APIRouter()


@router.get("/brief/{user_id}")
async def brief(user_id: str, uid: str = Depends(current_user_id)):
    """§27 morning brief: counts + top-3 opportunities with why-lines."""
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
    matches = (
        sb.table("matches")
        .select(
            "*, postings!inner(title,location,jd_text,verification,url,ats_job_id,"
            " companies(name,source,ats_type,careers_url))"
        )
        .eq("user_id", user_id)
        .order("score", desc=True)
        .limit(500)
        .execute()
        .data
        or []
    )
    scored = sorted(
        (
            m
            for m in matches
            if isinstance(m.get("score"), (int, float))
            and direct_careers_posting(m.get("postings") or {})
            and posting_eligible(m.get("postings") or {}, profile)
        ),
        key=lambda m: m["score"],
        reverse=True,
    )
    strong = [m for m in scored if m["score"] >= 0.65]
    low = [
        m
        for m in strong
        if isinstance(
            (competition := (m.get("reasons_json") or {}).get("competition")),
            (int, float),
        )
        and competition < 0.4
    ]
    top = []
    for m in low[:3]:
        p = m.get("postings") or {}
        r = m.get("reasons_json") or {}
        why = []
        if r.get("role"):
            if r.get("rule") == "role_duties" and r.get("duty_evidence"):
                why.append(f"Employer duty matches {r['role']}: {r['duty_evidence']}")
            else:
                why.append(f"Role matches {r['role']}")
        if r.get("competition") is not None:
            why.append(f"competition {r['competition']:.2f}")
        why.append(f"score {m['score']:.2f}")
        top.append(
            {
                "title": p.get("title"),
                "company": (p.get("companies") or {}).get("name"),
                "opportunity": round(m["score"] * 100),
                "competition": "LOW",
                "posted": p.get("location") or "",
                "why": why,
            }
        )
    return morning_brief(
        {
            "checked": len(matches),
            "matched": len(scored),
            "strong": len(strong),
            "low_competition": len(low),
            "high_opportunity": len([m for m in low if m["score"] >= 0.85]),
        },
        top,
    )


@router.get("/watchlist/{user_id}")
async def list_watchlist(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    sb = supabase()
    return (
        sb.table("company_watchlists")
        .select("*, companies(name)")
        .eq("user_id", user_id)
        .execute()
        .data
    )


@router.post("/watchlist/{user_id}")
async def add_watch(user_id: str, body: dict, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    company_id = body.get("company_id")
    if not company_id:
        raise HTTPException(400, "company_id required")
    sb = supabase()
    return (
        sb.table("company_watchlists")
        .upsert(
            {"user_id": user_id, "company_id": company_id},
            on_conflict="user_id,company_id",
        )
        .execute()
        .data
    )


@router.delete("/watchlist/{user_id}/{company_id}")
async def drop_watch(
    user_id: str, company_id: str, uid: str = Depends(current_user_id)
):
    require_user(user_id, uid)
    sb = supabase()
    sb.table("company_watchlists").delete().eq("user_id", user_id).eq(
        "company_id", company_id
    ).execute()
    return {"ok": True}


@router.get("/analytics/{user_id}")
async def analytics(user_id: str, uid: str = Depends(current_user_id)):
    """§47 MY JOB SEARCH + §38 source effectiveness — real outcomes only."""
    require_user(user_id, uid)
    sb = supabase()
    receipts = (
        sb.table("receipts")
        .select("id,application_id")
        .eq("user_id", user_id)
        .execute()
        .data
        or []
    )
    updates = {
        u.get("application_id"): u.get("parsed_status")
        for u in sb.table("status_updates")
        .select("application_id,parsed_status")
        .eq("user_id", user_id)
        .execute()
        .data
        or []
    }
    apps = [
        {
            "source": "feed",
            "approved": True,
            "applied": True,
            "interview": (updates.get(r.get("application_id")) or "")
            .lower()
            .startswith("interview"),
            "offer": (updates.get(r.get("application_id")) or "")
            .lower()
            .startswith("offer"),
        }
        for r in receipts
    ]
    return {
        "sources": source_effectiveness(apps),
        "personal": personal_ranking(
            [{"source": "feed", "interview": a["interview"]} for a in apps]
        ),
    }
