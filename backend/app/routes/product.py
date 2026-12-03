"""Logged-in product routes: profile, resumes, answers, settings, companies,
applications, inbox, council. All user-scoped + ownership-checked."""

import json
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict

from ..core.auth import current_user_id, require_user
from ..core.logging import log
from ..core.supabase import single_or_none, supabase
from ..lib.council import ADVISORS, Budget, advise, complexity
from ..lib.evidence import map_evidence, resume_health
from ..lib.parsedocs import ParseError, check_variant_key, extract_text
from ..workers.matching import direct_careers_posting
from ..workers.startup_intake import MANIFEST, plan_startups

router = APIRouter()
_council_budget = Budget()


@router.get("/profile/{user_id}")
async def get_profile(user_id: str, uid: str = Depends(current_user_id)):
    """Onboarding gate: null profile = new user -> redirect to /onboarding."""
    require_user(user_id, uid)
    sb = supabase()
    rows = sb.table("profiles").select("*").eq("user_id", user_id).execute().data or []
    return rows[0] if rows else None


@router.post("/profile/{user_id}")
async def save_profile(user_id: str, body: dict, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    allowed = {
        "target_roles",
        "locations",
        "location",
        "seniority",
        "name",
        "headline",
        "work_authorization",
        "sponsorship_required",
        "years_experience",
        "education",
        "role_family",
        "remote_mode",
        "salary_min",
        "salary_max",
        "employment_type",
        "industries",
        "company_size",
        "selectivity",
    }
    row = {"user_id": user_id, **{k: v for k, v in body.items() if k in allowed}}
    sb = supabase()
    return sb.table("profiles").upsert(row, on_conflict="user_id").execute().data


@router.get("/resumes/{user_id}")
async def list_resumes(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    sb = supabase()
    rows = (
        sb.table("resumes")
        .select("id,variant_key,version,created_at")
        .eq("user_id", user_id)
        .order("version", desc=True)
        .execute()
        .data
    )
    return rows


@router.post("/resumes/{user_id}/upload")
async def upload_resume(user_id: str, body: dict, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    source = (body.get("source_text") or "").strip()
    if len(source) < 50:
        raise HTTPException(400, "resume text too short to analyze")
    try:
        variant = check_variant_key(body.get("variant_key", "base"))
    except ParseError as e:
        raise HTTPException(400, str(e))
    return _store_resume(supabase(), user_id, source, variant)


def _store_resume(sb, user_id: str, source: str, variant: str) -> dict:
    existing = (
        sb.table("resumes")
        .select("version")
        .eq("user_id", user_id)
        .eq("variant_key", variant)
        .order("version", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    version = (existing[0].get("version") or 0) + 1 if existing else 1
    row = (
        sb.table("resumes")
        .insert(
            {
                "user_id": user_id,
                "variant_key": variant,
                "source_text": source,
                "version": version,
            }
        )
        .execute()
        .data[0]
    )
    return {
        "id": row["id"],
        "variant_key": variant,
        "version": version,
        "health": resume_health(source),
    }


@router.post("/resumes/{user_id}/upload-file")
async def upload_resume_file(
    user_id: str,
    file: Annotated[UploadFile, File(...)],
    variant_key: str = Form("base"),
    uid: str = Depends(current_user_id),
):
    """PDF/DOCX/TXT upload: extract text server-side, then the standard pipeline."""
    require_user(user_id, uid)
    try:
        variant = check_variant_key(variant_key)
        data = await file.read()
        source = extract_text(file.filename or "", data)
    except ParseError as e:
        raise HTTPException(400, str(e))
    finally:
        await file.close()
    return _store_resume(supabase(), user_id, source, variant)


@router.post("/resumes/{user_id}/from-tailored")
async def save_tailored_variant(
    user_id: str, body: dict, uid: str = Depends(current_user_id)
):
    """Role-specific variant: snapshot an existing tailored diff as a named variant.
    No new LLM call — the diff already passed the fabrication gate."""
    require_user(user_id, uid)
    try:
        variant = check_variant_key(body.get("variant_key", ""))
    except ParseError as e:
        raise HTTPException(400, str(e))
    sb = supabase()
    owner = single_or_none(
        sb.table("matches")
        .select("user_id,tailored_diff_json")
        .eq("id", body.get("match_id", ""))
    )
    if not owner:
        raise HTTPException(404, "match not found")
    require_user(owner.get("user_id", ""), uid)
    m = owner
    diff = (m.get("tailored_diff_json") or {}).get(
        "diff", m.get("tailored_diff_json") or {}
    )
    bullets = diff.get("bullets") or []
    if not bullets:
        raise HTTPException(409, "no tailored diff yet — run tailoring first")
    source = (diff.get("summary") or "") + "\n" + "\n".join(f"- {b}" for b in bullets)
    return _store_resume(sb, user_id, source.strip(), variant)


@router.get("/answers/{user_id}")
async def list_answers(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    sb = supabase()
    return sb.table("answer_library").select("*").eq("user_id", user_id).execute().data


@router.put("/answers/{user_id}/{key}")
async def save_answer(
    user_id: str, key: str, body: dict, uid: str = Depends(current_user_id)
):
    require_user(user_id, uid)
    if not (body.get("answer") or "").strip():
        raise HTTPException(400, "answer required")
    sb = supabase()
    return (
        sb.table("answer_library")
        .upsert(
            {
                "user_id": user_id,
                "question_key": key,
                "answer": body["answer"],
                "approved": bool(body.get("approved", True)),
            },
            on_conflict="user_id,question_key",
        )
        .execute()
        .data
    )


@router.get("/settings/{user_id}")
async def get_settings(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    sb = supabase()
    rows = (
        sb.table("user_settings").select("*").eq("user_id", user_id).execute().data
        or []
    )
    return (
        rows[0]
        if rows
        else {
            "user_id": user_id,
            "discovery_on": True,
            "auto_tailor_on": True,
            "email_monitoring_on": False,
            "notifications_on": True,
            "draft_suggestions_on": True,
        }
    )


@router.put("/settings/{user_id}")
async def save_settings(user_id: str, body: dict, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    allowed = {
        "discovery_on",
        "auto_tailor_on",
        "email_monitoring_on",
        "notifications_on",
        "draft_suggestions_on",
    }
    sb = supabase()
    return (
        sb.table("user_settings")
        .upsert(
            {"user_id": user_id, **{k: bool(body[k]) for k in allowed if k in body}},
            on_conflict="user_id",
        )
        .execute()
        .data
    )


@router.delete("/inbox/{user_id}/messages")
async def clear_imported_mail(user_id: str, uid: str = Depends(current_user_id)):
    """Privacy §62: delete imported job-mail history."""
    require_user(user_id, uid)
    sb = supabase()
    sb.table("status_updates").delete().eq("user_id", user_id).execute()
    return {"ok": True}


@router.get("/startups")
async def recent_startups(uid: str = Depends(current_user_id)):
    """Evidence-backed watchlist, separate from verified jobs and referrals."""
    as_of = datetime.now(timezone.utc).date()
    try:
        rows = plan_startups(json.loads(MANIFEST.read_text(encoding="utf-8")), as_of)
    except (OSError, ValueError, KeyError) as exc:
        log.error("Startup evidence unavailable: %s", type(exc).__name__)
        raise HTTPException(
            503, "Startup evidence is temporarily unavailable"
        ) from None
    fields = (
        "name",
        "tier",
        "website",
        "careers_url",
        "location_source",
        "signal",
        "recent_signal",
    )
    return {
        "as_of": as_of.isoformat(),
        "candidates": [
            {field: row[field] for field in fields}
            for row in rows
            if row["recent_signal"]
        ],
    }


@router.get("/companies")
async def list_companies(uid: str = Depends(current_user_id)):
    sb = supabase()
    companies = sb.table("companies").select("*").limit(200).execute().data or []
    postings = (
        sb.table("postings")
        .select("company_id,url,ats_job_id,companies(source,ats_type,careers_url)")
        .eq("verification", "VERIFIED")
        .limit(2000)
        .execute()
        .data
        or []
    )
    counts: dict[str, int] = {}
    for p in postings:
        if direct_careers_posting(p):
            counts[p.get("company_id", "")] = counts.get(p.get("company_id", ""), 0) + 1
    watched = set()
    try:
        watched = {
            w.get("company_id")
            for w in sb.table("company_watchlists")
            .select("company_id")
            .eq("user_id", uid)
            .execute()
            .data
            or []
        }
    except Exception as e:
        log.debug(f"watchlist lookup skipped: {e}")
    return [
        {
            **c,
            "open_roles": counts.get(c.get("id"), 0),
            "watched": c.get("id") in watched,
        }
        for c in companies
    ]


@router.get("/applications/{user_id}")
async def list_applications(
    user_id: str, status: str = "", uid: str = Depends(current_user_id)
):
    require_user(user_id, uid)
    sb = supabase()
    q = (
        sb.table("applications")
        .select("*, postings(title,companies(name))")
        .eq("user_id", user_id)
    )
    if status:
        q = q.eq("approval_state", status)
    return q.order("created_at", desc=True).execute().data


class ApplicationOutcomePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["applied", "interviewing", "offer", "rejected", "ghosted"]


@router.patch("/applications/{app_id}/outcome")
async def update_application_outcome(
    app_id: str, body: ApplicationOutcomePayload, uid: str = Depends(current_user_id)
):
    sb = supabase()
    application = single_or_none(
        sb.table("applications").select("user_id,approval_state").eq("id", app_id)
    )
    if not application:
        raise HTTPException(404, "application not found")
    require_user(application["user_id"], uid)
    if application["approval_state"] != "approved":
        raise HTTPException(409, "application must be approved and submitted first")

    receipts = (
        sb.table("receipts")
        .select("method,fields_json")
        .eq("application_id", app_id)
        .eq("user_id", uid)
        .execute()
        .data
        or []
    )
    if not any(
        (receipt.get("fields_json") or {}).get("ok", receipt.get("method") == "manual")
        is True
        for receipt in receipts
    ):
        raise HTTPException(409, "application must be submitted first")

    updated = (
        sb.table("applications")
        .update({"outcome": body.outcome})
        .eq("id", app_id)
        .eq("user_id", uid)
        .eq("approval_state", "approved")
        .execute()
        .data
    )
    if not updated:
        raise HTTPException(409, "application changed before outcome could be saved")
    return {"outcome": body.outcome}


@router.get("/inbox/{user_id}")
async def list_inbox(
    user_id: str, category: str = "", uid: str = Depends(current_user_id)
):
    require_user(user_id, uid)
    sb = supabase()
    rows = (
        sb.table("status_updates")
        .select("*")
        .eq("user_id", user_id)
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )
    if category:
        rows = [
            r
            for r in rows
            if (r.get("parsed_status") or "").lower().startswith(category.lower()[:5])
        ]
    return rows


@router.post("/council/{match_id}")
async def run_council(match_id: str, uid: str = Depends(current_user_id)):
    """Selective council on one match: evidence -> router -> votes -> blind review ->
    chairman -> persisted session. Cached per match evidence."""
    from ..lib.opportunity import competition_level, freshness

    sb = supabase()
    m = single_or_none(
        sb.table("matches").select("*, postings(*, companies(*))").eq("id", match_id)
    )
    if not m:
        raise HTTPException(404, "match not found")
    require_user(m["user_id"], uid)
    p, c = m.get("postings") or {}, (m.get("postings") or {}).get("companies") or {}
    fresh = freshness(p.get("posted_at") or p.get("first_seen_at"))
    comp = competition_level(
        {
            "age_h": fresh.get("age_h") or 10**9,
            "team_size": c.get("team_size"),
            "has_data": True,
        }
    )
    evidence = {
        "employer": c.get("name") or "UNKNOWN",
        "verification": "VERIFIED" if p.get("url") else "UNCERTAIN",
        "jd_words": len((p.get("jd_text") or "").split()),
        "competition": comp["level"],
        "fit": round((m.get("score") or 0) * 100),
        "opportunity": round((m.get("score") or 0) * 100),
        "source_confidence": 0.7,
        "salary_known": bool(p.get("salary_min") or p.get("salary_max")),
    }
    from ..lib.canonical import content_hash

    key = content_hash(match_id + str(sorted(evidence.items())))
    out = _council_budget.verdict(evidence, key)
    if not out.get("cached"):
        session = (
            sb.table("council_sessions")
            .insert(
                {
                    "user_id": uid,
                    "posting_id": m.get("posting_id"),
                    "complexity": complexity(evidence),
                    "mode": out["mode"],
                }
            )
            .execute()
            .data[0]
        )
        advisors = (
            ADVISORS
            if out["mode"] == "full"
            else (
                ADVISORS[:4]
                if out["mode"] == "fast"
                else ("candidate_match", "opportunity")
            )
        )
        votes = {a: advise(a, evidence) for a in advisors}
        for advisor, v in votes.items():
            sb.table("council_votes").insert(
                {
                    "session_id": session["id"],
                    "advisor": advisor,
                    "decision": v["decision"],
                    "confidence": v["confidence"],
                    "reasoning": v["reasoning"],
                }
            ).execute()
        vd = out["verdict"]
        sb.table("council_verdicts").insert(
            {
                "session_id": session["id"],
                "agreement": vd["agreement"],
                "clashes": vd["clashes"],
                "blind_spots": vd["blind_spots"],
                "recommendation": vd["recommendation"],
                "confidence": vd["confidence"],
                "first_step": vd["first_step"],
                "dissent_json": vd["dissent"],
            }
        ).execute()
        out = {**out, "session_id": session["id"]}
    return out


@router.get("/evidence/{match_id}")
async def evidence_map(match_id: str, uid: str = Depends(current_user_id)):
    """§41: every tailored claim -> source lines. Trust, rendered."""
    sb = supabase()
    m = single_or_none(
        sb.table("matches").select("*, postings(jd_text)").eq("id", match_id)
    )
    if not m:
        raise HTTPException(404, "match not found")
    require_user(m["user_id"], uid)
    diff = (m.get("tailored_diff_json") or {}).get(
        "diff", m.get("tailored_diff_json") or {}
    )
    resumes = sb.table("resumes").select("source_text").eq(
        "user_id", m["user_id"]
    ).order("version", desc=True).limit(1).execute().data or [{"source_text": ""}]
    return map_evidence(diff.get("bullets", []), resumes[0].get("source_text", ""))
