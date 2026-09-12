"""Ashby adapter. Discovery: public posting API. Submit: browser-driven (simpler than Workday)."""

import httpx

from ..core.logging import log
from ..core.supabase import supabase
from ..lib.rate_limit import throttle
from .base import (
    FormStateStore,
    fill_first,
    looks_submitted,
    run_with_attempts,
    upload_resume,
)


async def fetch_ashby_board(client: httpx.AsyncClient, board: str) -> list[dict]:
    await throttle("api.ashbyhq.com")
    try:
        r = await client.get(
            f"https://api.ashbyhq.com/posting-api/job-board/{board}", timeout=30
        )
        r.raise_for_status()
        jobs = r.json().get("jobs", [])
        return [
            {
                "ats_job_id": j.get("id"),
                "title": j.get("title"),
                "location": j.get("locationName"),
                "url": j.get("jobUrl"),
                "jd_text": j.get("descriptionHtml") or j.get("descriptionPlain"),
                "posted_at": j.get("publishedAt"),
                "form_def": j.get("applicationFormDefinition") or {},
            }  # H2 harvester fuel
            for j in jobs
            if j.get("id")
        ]
    except Exception as e:
        log.warning(f"ashby fetch failed board={board}: {e}")
        return []


async def run_ashby_discovery():
    from datetime import datetime, timezone

    from ..lib.canonical import stamp_seen, version_changed
    from ..workers.discovery import new_status

    sb = supabase()
    st = new_status("ashby")
    now_iso = datetime.now(timezone.utc).isoformat()
    companies = (
        sb.table("companies").select("*").eq("ats_type", "ashby").execute().data or []
    )
    async with httpx.AsyncClient(timeout=30) as c:
        for co in companies:
            if not co.get("ats_board_token"):
                continue
            st["boards"] += 1
            try:
                jobs = await fetch_ashby_board(c, co["ats_board_token"])
                st["boardsOk"] += 1
                st["jobsFound"] += len(jobs)
                rows = [
                    stamp_seen(
                        {
                            "company_id": co["id"],
                            **{k: v for k, v in j.items() if k != "form_def"},
                        },
                        now_iso,
                    )
                    for j in jobs
                ]
                saved_by_key: dict[str, str] = {}
                for k in range(0, len(rows), 100):
                    for r in (
                        sb.table("postings")
                        .upsert(rows[k : k + 100], on_conflict="company_id,ats_job_id")
                        .execute()
                        .data
                        or []
                    ):
                        if r.get("ats_job_id") and r.get("id"):
                            saved_by_key[r["ats_job_id"]] = r["id"]
                known = {
                    r.get("ats_job_id"): r.get("content_hash")
                    for r in sb.table("postings")
                    .select("ats_job_id,content_hash")
                    .eq("company_id", co["id"])
                    .execute()
                    .data
                    or []
                }
                versions = []
                for row in rows:
                    pid = saved_by_key.get(row["ats_job_id"])
                    if not pid:
                        continue
                    changed, new_hash = version_changed(
                        known.get(row["ats_job_id"]), row.get("jd_text", "")
                    )
                    if changed:
                        versions.append(
                            {
                                "posting_id": pid,
                                "content_hash": new_hash,
                                "jd_text": (row.get("jd_text") or "")[:8000],
                                "seen_at": now_iso,
                            }
                        )
                for k in range(0, len(versions), 100):
                    sb.table("posting_versions").insert(versions[k : k + 100]).execute()
                st["jobsEmitted"] += len(rows)
                log.info(f"ashby ok {co['name']}")
            except Exception as e:
                st["errors"].append(
                    f"ashby:{co.get('ats_board_token')}: {type(e).__name__}: {e}"
                )
                log.error(f"ashby fail {co.get('name')}: {e}", exc_info=True)
    if st["errors"] and st["boardsOk"] == 0 and st["boards"] > 0:
        st["status"] = "failed"
    elif st["errors"]:
        st["status"] = "degraded"
    return st


NAME = ["input[name='name']", "#name"]
EMAIL = ["input[name='email']", "#email", "input[type='email']"]
PHONE = ["input[name='phone']", "#phone"]
RESUME = ["input[type='file']"]
SUBMIT = ["button[type='submit']", "button:has-text('Submit application')"]

store = FormStateStore()


async def submit_flow(
    page, attempts: list, *, job_url: str, answers: dict, resume_path: str
) -> bool:
    key = f"ashby:{job_url}"
    state = await store.load(key) or {"step": "start"}
    attempts.append(f"goto {job_url} (resume from {state['step']})")
    await page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
    await fill_first(page, NAME, answers.get("name", ""), "name", attempts)
    await fill_first(page, EMAIL, answers.get("email", ""), "email", attempts)
    await fill_first(page, PHONE, answers.get("phone", ""), "phone", attempts)
    for q, v in (answers.get("custom") or {}).items():
        await fill_first(
            page,
            [f"label:has-text('{q}') + input", f"input[name='{q}']"],
            str(v),
            f"custom:{q}",
            attempts,
        )
    await store.save(key, {"step": "filled"})
    if resume_path:
        await upload_resume(page, RESUME, resume_path, attempts)
    await store.save(key, {"step": "resume"})
    for sel in SUBMIT:
        try:
            loc = page.locator(sel)
            if await loc.count() > 0:
                await loc.first.click()
                attempts.append(f"submit: clicked {sel}")
                break
        except Exception as e:
            attempts.append(f"submit: {sel} failed ({type(e).__name__})")
    await page.wait_for_timeout(4000)
    ok = await looks_submitted(page)
    attempts.append(f"confirm: {'SUBMITTED' if ok else 'no confirmation text'}")
    await store.save(key, {"step": "submitted" if ok else "unconfirmed"})
    return ok


async def submit(
    job_url: str, answers: dict, resume_path: str = ""
) -> tuple[bool, list]:
    return await run_with_attempts(
        "ashby/submit",
        lambda page, attempts: submit_flow(
            page, attempts, job_url=job_url, answers=answers, resume_path=resume_path
        ),
    )
