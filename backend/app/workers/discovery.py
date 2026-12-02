from __future__ import annotations

import httpx

from ..core.logging import log
from ..core.supabase import supabase
from ..lib.canonical import stamp_seen, version_changed
from ..lib.rate_limit import throttle


def track_version(sb, posting_id: str, jd_text: str, now_iso: str) -> str:
    """§15: insert a posting_versions row only when content actually changed."""
    from ..lib.canonical import version_changed

    latest = (
        sb.table("posting_versions")
        .select("content_hash")
        .eq("posting_id", posting_id)
        .order("seen_at", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    old = latest[0].get("content_hash") if latest else None
    changed, new_hash = version_changed(old, jd_text or "")
    if changed:
        sb.table("posting_versions").insert(
            {
                "posting_id": posting_id,
                "content_hash": new_hash,
                "jd_text": (jd_text or "")[:8000],
                "seen_at": now_iso,
            }
        ).execute()
        if old is not None:
            sb.table("postings").update({"last_changed_at": now_iso}).eq(
                "id", posting_id
            ).execute()
    return "NEW" if old is None else ("UPDATED" if changed else "UNCHANGED")


def new_status(ats: str) -> dict:
    return {
        "ats": ats,
        "status": "ok",
        "boards": 0,
        "boardsOk": 0,
        "jobsFound": 0,
        "jobsEmitted": 0,
        "errors": [],
    }


async def fetch_greenhouse_board(client: httpx.AsyncClient, token: str) -> list[dict]:
    """?content=true embeds full JD HTML in the list response — no per-job calls."""
    await throttle("boards-api.greenhouse.io")
    r = await client.get(
        f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true",
        timeout=30,
    )
    r.raise_for_status()
    payload = r.json()
    jobs = payload.get("jobs")
    total = payload.get("meta", {}).get("total")
    if not isinstance(jobs, list) or type(total) is not int or total != len(jobs):
        raise ValueError("incomplete Greenhouse board snapshot")
    ids = {str(job["id"]) for job in jobs}
    if len(ids) != total:
        raise ValueError("duplicate jobs in Greenhouse board snapshot")
    return jobs


async def fetch_greenhouse_questions(
    client: httpx.AsyncClient, token: str, job_id: str
) -> dict:
    """H1 harvester: full application form schema for one job — no browser needed."""
    await throttle("boards-api.greenhouse.io")
    r = await client.get(
        f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{job_id}?questions=true",
        timeout=30,
    )
    r.raise_for_status()
    j = r.json()
    return {
        "questions": j.get("questions", []),
        "location_questions": j.get("location_questions", []),
        "compliance": j.get("compliance", []),
    }


def normalize_greenhouse(company_id: str, j: dict) -> dict:
    loc = j.get("location") or {}
    return {
        "company_id": company_id,
        "ats_job_id": str(j["id"]),
        "title": j.get("title"),
        "location": loc.get("name") if isinstance(loc, dict) else loc,
        "url": j.get("absolute_url"),
        "jd_text": j.get("content"),
        "posted_at": j.get("first_published") or j.get("updated_at"),
    }


async def fetch_lever_board(client: httpx.AsyncClient, token: str) -> list[dict]:
    """mode=json mandatory; default limit is 25 — ask for 200."""
    await throttle("api.lever.co")
    r = await client.get(
        f"https://api.lever.co/v0/postings/{token}?mode=json&limit=200", timeout=30
    )
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else data.get("data", [])


def normalize_lever(company_id: str, j: dict) -> dict:
    import datetime

    posted = None
    created = j.get("createdAt")
    # epoch MILLISECONDS — not seconds, not ISO. Anything else -> None, never crash.
    if isinstance(created, bool):
        created = None
    if isinstance(created, (int, float)):
        try:
            posted = datetime.datetime.fromtimestamp(
                created / 1000, tz=datetime.timezone.utc
            ).isoformat()
        except (OverflowError, OSError, ValueError):
            posted = None
    return {
        "company_id": company_id,
        "ats_job_id": j.get("id"),
        "title": j.get("text"),
        "location": (j.get("categories") or {}).get("location"),
        "url": j.get("hostedUrl"),
        "jd_text": j.get("description") or j.get("descriptionPlain"),
        "posted_at": posted,
    }


async def _poll(ats: str, fetch, normalize) -> dict:
    from datetime import datetime, timezone

    st = new_status(ats)
    sb = supabase()
    companies = (
        sb.table("companies").select("*").eq("ats_type", ats).execute().data or []
    )
    async with httpx.AsyncClient(timeout=30) as c:
        for co in companies:
            token = co.get("ats_board_token")
            if not token:
                continue
            st["boards"] += 1
            try:
                now_iso = datetime.now(timezone.utc).isoformat()
                jobs = await fetch(c, token)
                st["boardsOk"] += 1
                st["jobsFound"] += len(jobs)
                rows = [stamp_seen(normalize(co["id"], j), now_iso) for j in jobs]
                saved_ids: dict[str, str] = {}
                known: dict[str, str | None] = {}
                if ats == "greenhouse":
                    saved = (
                        sb.rpc(
                            "reconcile_greenhouse_board",
                            {
                                "p_company_id": co["id"],
                                "p_board_token": token,
                                "p_observed_at": now_iso,
                                "p_jobs": rows,
                            },
                        )
                        .execute()
                        .data
                        or []
                    )
                    saved_ids = {r["ats_job_id"]: r["id"] for r in saved}
                    known = {r["ats_job_id"]: r["previous_hash"] for r in saved}
                else:
                    # Lever remains a bounded fetch and cannot confirm omitted jobs.
                    for k in range(0, len(rows), 100):
                        saved = (
                            sb.table("postings")
                            .upsert(
                                rows[k : k + 100], on_conflict="company_id,ats_job_id"
                            )
                            .execute()
                            .data
                            or []
                        )
                        saved_ids.update(
                            (r["ats_job_id"], r["id"])
                            for r in saved
                            if r.get("ats_job_id") and r.get("id")
                        )
                    if saved_ids:
                        known = {
                            r.get("ats_job_id"): r.get("content_hash")
                            for r in sb.table("postings")
                            .select("ats_job_id,content_hash")
                            .eq("company_id", co["id"])
                            .execute()
                            .data
                            or []
                        }
                if saved_ids:
                    versions, changed_ids = [], []
                    for row in rows:
                        pid = saved_ids.get(row["ats_job_id"])
                        if not pid:
                            continue
                        old = known.get(row["ats_job_id"])
                        changed, new_hash = version_changed(old, row.get("jd_text", ""))
                        if changed:
                            versions.append(
                                {
                                    "posting_id": pid,
                                    "content_hash": new_hash,
                                    "jd_text": (row.get("jd_text") or "")[:8000],
                                    "seen_at": now_iso,
                                }
                            )
                            if old is not None and ats != "greenhouse":
                                changed_ids.append(pid)
                    for k in range(0, len(versions), 100):
                        sb.table("posting_versions").insert(
                            versions[k : k + 100]
                        ).execute()
                    for pid in changed_ids:
                        sb.table("postings").update({"last_changed_at": now_iso}).eq(
                            "id", pid
                        ).execute()
                st["jobsEmitted"] += (
                    len(saved_ids) if ats == "greenhouse" else len(rows)
                )
                log.info(f"{ats} ok {co.get('name')}")
            except Exception as e:
                st["errors"].append(f"{ats}:{token}: {type(e).__name__}: {e}")
                log.error(f"{ats} fail {co.get('name')}: {e}", exc_info=True)
    if st["errors"] and st["boardsOk"] == 0 and st["boards"] > 0:
        st["status"] = "failed"
    elif st["errors"]:
        st["status"] = "degraded"
    return st


async def run_greenhouse_discovery() -> dict:
    return await _poll("greenhouse", fetch_greenhouse_board, normalize_greenhouse)


async def run_lever_discovery() -> dict:
    return await _poll("lever", fetch_lever_board, normalize_lever)


async def harvest_form_maps() -> dict:
    """H1+H2: pull form schemas into company_form_maps — free maps, zero browser time."""
    from ..adapters.ashby import fetch_ashby_board

    sb = supabase()
    harvested, errors = 0, []
    async with httpx.AsyncClient(timeout=30) as c:
        gh = (
            sb.table("companies")
            .select("*")
            .eq("ats_type", "greenhouse")
            .execute()
            .data
            or []
        )
        for co in gh:
            token = co.get("ats_board_token")
            if not token:
                continue
            try:
                jobs = await fetch_greenhouse_board(c, token)
                if not jobs:
                    continue
                schema = await fetch_greenhouse_questions(c, token, str(jobs[0]["id"]))
                sb.table("company_form_maps").upsert(
                    {
                        "company_id": co["id"],
                        "ats_type": "greenhouse",
                        "form_schema_json": schema,
                    },
                    on_conflict="company_id",
                ).execute()
                harvested += 1
            except Exception as e:
                errors.append(f"greenhouse:{token}: {e}")
        ash = (
            sb.table("companies").select("*").eq("ats_type", "ashby").execute().data
            or []
        )
        for co in ash:
            token = co.get("ats_board_token")
            if not token:
                continue
            try:
                jobs = await fetch_ashby_board(c, token)
                if not jobs:
                    continue
                sb.table("company_form_maps").upsert(
                    {
                        "company_id": co["id"],
                        "ats_type": "ashby",
                        "form_schema_json": jobs[0].get("form_def", {}),
                    },
                    on_conflict="company_id",
                ).execute()
                harvested += 1
            except Exception as e:
                errors.append(f"ashby:{token}: {e}")
    return {"harvested": harvested, "errors": errors}
