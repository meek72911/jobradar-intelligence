"""Workday cxs poller (Lane C4, capped). Traps handled: limit=20 hard, prose postedOn,
no-CORS (server-side only here), 10k cap, unguessable triple via robots.txt Sitemap line."""

from __future__ import annotations

import re

import httpx

from ..core.logging import log
from ..core.supabase import supabase
from ..lib.rate_limit import throttle
from .discovery import new_status

PAGE = 20  # hard ceiling — higher returns [] with HTTP 200
MAX_OFFSET = 10000
HEADERS = {
    "Accept": "application/json",
    "Accept-Language": "en-US",
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 job-agent/1.0",
}


def parse_board_url(url: str) -> dict | None:
    """Decompose a Workday posting/careers URL into {host, tenant, site}."""
    m = re.match(
        r"https?://([^/]+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)",
        url or "",
    )
    if not m:
        return None
    host, site = m.group(1), m.group(2)
    tenant = host.split(".")[0]
    if site in ("job", "jobs"):
        return None
    return {"host": host, "tenant": tenant, "site": site}


async def discover_board(client: httpx.AsyncClient, tenant: str) -> dict | None:
    """robots.txt Sitemap line names the site outright — read it, don't brute-force."""
    for shard in ("wd1", "wd2", "wd3", "wd5", "wd10", "wd12"):
        host = f"{tenant}.{shard}.myworkdayjobs.com"
        try:
            r = await client.get(f"https://{host}/robots.txt", timeout=15)
            if r.status_code != 200:
                continue
            m = re.search(r"Sitemap:\s*https?://[^/]+/([^/\s]+)/sitemap\.xml", r.text)
            if m:
                return {"host": host, "tenant": tenant, "site": m.group(1)}
        except Exception as e:
            log.debug(f"robots check skipped {tenant}: {e}")
            continue
    return None


def api_root(board: dict) -> str:
    return f"https://{board['host']}/wday/cxs/{board['tenant']}/{board['site']}"


async def fetch_board(
    client: httpx.AsyncClient, board: dict
) -> tuple[list[dict], bool]:
    """Returns (stubs, complete). complete=False means pagination was unsafe — abort, don't commit partial."""
    await throttle(board["host"])
    stubs, offset = [], 0
    try:
        while offset < MAX_OFFSET:
            r = await client.post(
                f"{api_root(board)}/jobs",
                json={
                    "appliedFacets": {},
                    "limit": PAGE,
                    "offset": offset,
                    "searchText": "",
                },
                headers=HEADERS,
                timeout=30,
            )
            r.raise_for_status()
            data = r.json()
            batch = data.get("jobPostings") or []
            total = data.get("total", 0)
            if offset == 0 and total >= MAX_OFFSET:
                return stubs, False  # capped tenant — flag, don't silently truncate
            if not batch:
                return (
                    stubs,
                    offset >= total,
                )  # empty page past the end = done; else unsafe
            stubs.extend(batch)
            offset += PAGE
            if offset >= total:
                return stubs, True
        return stubs, False
    except Exception as e:
        log.warning(f"workday page failed {board}: {e}")
        return stubs, False


def normalize_stub(company_id: str, board: dict, s: dict) -> dict | None:
    title, path = s.get("title"), s.get("externalPath")
    if not title or not path:
        return None  # un-actionable stub survives nothing; rest of board does
    return {
        "company_id": company_id,
        "ats_job_id": path.strip("/").split("/")[-1][:120],
        "title": title,
        "location": s.get("locationsText"),
        "url": f"https://{board['host']}/en-US/{board['site']}{path}",
    }


async def fetch_detail(client: httpx.AsyncClient, board: dict, path: str) -> dict:
    r = await client.get(
        f"{api_root(board)}{path}",
        headers={"Accept": "application/json", "Accept-Language": "en-US"},
        timeout=30,
    )
    r.raise_for_status()
    return r.json().get("jobPostingInfo", {})


async def run_workday_discovery() -> dict:
    st = new_status("workday")
    sb = supabase()
    companies = (
        sb.table("companies").select("*").eq("ats_type", "workday").execute().data or []
    )
    async with httpx.AsyncClient(timeout=30) as c:
        for co in companies:
            token = co.get("ats_board_token")  # stores full careers URL or tenant
            if not token:
                continue
            st["boards"] += 1
            try:
                board = parse_board_url(token) or await discover_board(c, token)
                if not board:
                    raise ValueError(f"cannot resolve board for {token}")
                stubs, complete = await fetch_board(c, board)
                if not complete:
                    st["errors"].append(
                        f"workday:{token}: pagination unsafe — skipped, not committed"
                    )
                    continue
                st["boardsOk"] += 1
                st["jobsFound"] += len(stubs)
                for s in stubs:
                    row = normalize_stub(co["id"], board, s)
                    if row:
                        sb.table("postings").upsert(
                            row, on_conflict="company_id,ats_job_id"
                        ).execute()
                        st["jobsEmitted"] += 1
            except Exception as e:
                st["errors"].append(f"workday:{token}: {type(e).__name__}: {e}")
    if st["errors"] and st["boardsOk"] == 0 and st["boards"] > 0:
        st["status"] = "failed"
    elif st["errors"]:
        st["status"] = "degraded"
    return st
