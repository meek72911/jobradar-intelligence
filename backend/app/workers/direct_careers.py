"""Read current vacancies from approved employer-owned HTML; never follow apply links."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.robotparser import RobotFileParser
from uuid import NAMESPACE_URL, uuid5

import httpx
from lxml import html

from ..core.supabase import supabase
from ..lib.canonical import stamp_seen

ROOT = "https://careers.tmlc.in"
COMPANY = "The Machine Learning Company"
COMPANY_ID = str(uuid5(NAMESPACE_URL, "jobradar:direct-careers:tmlc.in"))
AGENT = "JobRadar/1.0"
MAX_BODY = 750_000
MAX_ROLES = 20
ROLE = re.compile(r"/jobs/[a-z0-9]+(?:-[a-z0-9]+)*")
CLOSED = re.compile(
    r"no longer accepting|applications? (?:are )?closed|position (?:has been |is )?filled",
    re.IGNORECASE,
)
YEARS = re.compile(
    r"\b(\d{1,2}(?:\s*(?:to|[-–])\s*\d{1,2})?\+?)\s+years?\s+of\s+experience",
    re.IGNORECASE,
)
FACTS = (
    ("Python", r"\bpython\b"),
    ("FastAPI", r"\bfastapi\b"),
    ("LLMs", r"\bllms?\b"),
    ("RAG", r"\brag\b"),
    ("AI agents", r"\bai agents?\b"),
    ("automation", r"\bautomation\b"),
)


def paths_from_index(text: str) -> list[str]:
    tree = html.fromstring(text)
    cards = tree.xpath(
        '//a[contains(concat(" ",normalize-space(@class)," ")," role-card ")]'
    )
    paths = [card.get("href") or "" for card in cards]
    if not 0 < len(paths) <= MAX_ROLES or any(not ROLE.fullmatch(p) for p in paths):
        raise ValueError("Unknown employer index layout")
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate roles in employer index")
    return paths


def record_from_detail(path: str, text: str) -> dict:
    if not ROLE.fullmatch(path):
        raise ValueError("Unknown employer detail path")
    tree = html.fromstring(text)
    heading = tree.xpath("//h1")
    metadata = tree.xpath(
        '//*[contains(concat(" ",normalize-space(@class)," ")," meta-chip ")]'
    )
    sections = tree.xpath(
        '//section[contains(concat(" ",normalize-space(@class)," ")," role-body ")]'
    )
    if len(heading) != 1 or len(metadata) != 3 or len(sections) != 1:
        raise ValueError("Unknown employer detail layout")
    title = " ".join(heading[0].text_content().split())
    loc = " ".join(metadata[1].text_content().split())
    body = " ".join(sections[0].text_content().split())
    if (
        not 0 < len(title) <= 160
        or not 0 < len(loc) <= 100
        or len(body) < 250
        or CLOSED.search(body)
        or not tree.xpath("//a[@href=$apply]", apply=path + "/apply")
    ):
        raise ValueError("Role is closed or lacks open-job evidence")
    # Store factual metadata, not the employer's job-description prose.
    skills = [
        label for label, pattern in FACTS if re.search(pattern, body, re.IGNORECASE)
    ]
    facts = ["Listed skills and topics: " + ", ".join(skills)] if skills else []
    facts.extend(f"{y} years of experience" for y in dict.fromkeys(YEARS.findall(body)))
    if re.search(
        r"\bbuild\b.{0,60}\b(?:genai|llms?|ai agents?)\b", body, re.IGNORECASE
    ):
        facts.append("Build GenAI applications")
    url = ROOT + path
    return {
        "company_id": COMPANY_ID,
        "ats_job_id": "direct:" + hashlib.sha256(url.encode()).hexdigest(),
        "title": title,
        "location": loc,
        "url": url,
        "jd_text": ". ".join(facts),
    }


async def _read(client: httpx.AsyncClient, path: str, *, robots: bool = False) -> str:
    if path not in {"/", "/robots.txt"} and not ROLE.fullmatch(path):
        raise ValueError("Non-employer path")
    # Fixed hostname, redirects off, bounded read, no credentials or subrequests.
    async with client.stream("GET", ROOT + path) as response:
        if robots and response.status_code == 404:
            return ""
        if response.status_code != 200:
            raise ValueError("Employer responded with a non-OK status")
        expected = "text/plain" if robots else "text/html"
        if (
            response.headers.get("content-type", "").split(";", 1)[0].lower()
            != expected
        ):
            raise ValueError("Unexpected employer response type")
        data = bytearray()
        async for chunk in response.aiter_bytes():
            if len(data) + len(chunk) > MAX_BODY:
                raise ValueError("Employer response exceeds size cap")
            data.extend(chunk)
        return data.decode("utf-8")


async def collect(*, client: httpx.AsyncClient) -> list[dict]:
    rules = RobotFileParser()
    rules.parse((await _read(client, "/robots.txt", robots=True)).splitlines())
    if not rules.can_fetch(AGENT, ROOT + "/"):
        raise ValueError("Employer robots policy disallows careers index")
    delay = max(rules.crawl_delay(AGENT) or 0, rules.crawl_delay("*") or 0, 1)
    if delay > 10 or rules.request_rate(AGENT) or rules.request_rate("*"):
        raise ValueError("Employer crawl limits require review")
    await asyncio.sleep(delay)
    paths = paths_from_index(await _read(client, "/"))
    jobs = []
    for path in paths:
        if not rules.can_fetch(AGENT, ROOT + path):
            raise ValueError("Employer robots policy disallows role detail")
        await asyncio.sleep(delay)
        jobs.append(record_from_detail(path, await _read(client, path)))
    return jobs


async def run_direct_careers_discovery(*, apply: bool = False) -> dict:
    # A failed, incomplete, or empty snapshot leaves all existing records unchanged.
    report = {
        "status": "failed",
        "sources": 1,
        "sources_ok": 0,
        "jobs": 0,
        "errors": [],
    }
    try:
        observed = datetime.now(timezone.utc).isoformat()
        async with httpx.AsyncClient(
            headers={"User-Agent": AGENT},
            follow_redirects=False,
            timeout=10,
        ) as client:
            jobs = await collect(client=client)
        if apply:
            db = supabase()
            db.table("companies").upsert(
                {
                    "id": COMPANY_ID,
                    "name": COMPANY,
                    "ats_type": "unknown",
                    "source": "direct-careers",
                    "careers_url": ROOT + "/",
                },
                on_conflict="id",
                ignore_duplicates=True,
            ).execute()
            db.table("postings").upsert(
                [stamp_seen(j, observed) for j in jobs],
                on_conflict="company_id,ats_job_id",
            ).execute()
        report.update(status="ok", sources_ok=1, jobs=len(jobs))
    except Exception as exc:
        report["errors"].append(type(exc).__name__)
    return report


if __name__ == "__main__":
    # The module entry point is read-only. Mutating refresh requires an exact target URL.
    report = asyncio.run(run_direct_careers_discovery())
    print(json.dumps({"mode": "dry-run", **report}))
    raise SystemExit(0 if report["status"] == "ok" else 1)
