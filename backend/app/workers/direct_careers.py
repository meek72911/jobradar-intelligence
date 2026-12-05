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

from ..core.logging import log
from ..core.supabase import supabase
from ..lib.canonical import stamp_seen
from ..lib.role_duties import duty_facts, experience_requirements

ROOT = "https://careers.tmlc.in"
COMPANY = "The Machine Learning Company"
COMPANY_ID = str(uuid5(NAMESPACE_URL, "jobradar:direct-careers:tmlc.in"))
VEBIX_ROOT = "https://vebixautomation.com"
VEBIX_COMPANY_ID = "c6f7b735-4388-5dd8-9e65-aa0cb0f317a1"
KYVO_ROOT = "https://kyvo-ai.com"
KYVO_COMPANY_ID = "a4195c5a-c358-59ab-9c8d-cdb34f8aa51d"
AGENT = "JobRadar/1.0"
MAX_BODY = 750_000
MAX_ROLES = 20
ROLE = re.compile(r"/jobs/[a-z0-9]+(?:-[a-z0-9]+)*")
VEBIX_ROLE = re.compile(r"/careers/[a-z0-9]+(?:-[a-z0-9]+)*")
CLOSED = re.compile(
    r"no longer accepting|applications? (?:are )?closed|position (?:has been |is )?filled",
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
    return _job(COMPANY_ID, ROOT + path, title, loc, body)


def _job(company_id: str, url: str, title: str, location: str, body: str) -> dict:
    # Store factual metadata, not the employer's job-description prose.
    skills = [
        label for label, pattern in FACTS if re.search(pattern, body, re.IGNORECASE)
    ]
    facts = ["Listed skills and topics: " + ", ".join(skills)] if skills else []
    facts.extend(duty_facts(body))
    for match in experience_requirements(body.casefold()):
        start = match.start()
        months = re.search(
            r"\b\d{1,2} months?\s*(?:to|[-–])\s*$", body[:start], re.IGNORECASE
        )
        if months:
            start = months.start()
        fact = body[start : match.end()]
        if fact not in facts:
            facts.append(fact)
    if re.search(
        r"\bbuild\b.{0,60}\b(?:genai|llms?|ai agents?)\b", body, re.IGNORECASE
    ):
        facts.append("Build GenAI applications")
    return {
        "company_id": company_id,
        "ats_job_id": "direct:" + hashlib.sha256(url.encode()).hexdigest(),
        "title": title,
        "location": location,
        "url": url,
        "jd_text": ". ".join(facts),
    }


async def _read(
    client: httpx.AsyncClient, path: str, *, robots: bool = False, root: str = ROOT
) -> str:
    allowed = (
        (path in {"/", "/robots.txt"} or ROLE.fullmatch(path))
        if root == ROOT
        else (
            root == VEBIX_ROOT
            and (path in {"/careers", "/robots.txt"} or VEBIX_ROLE.fullmatch(path))
        )
    )
    if not allowed and not (root == KYVO_ROOT and path in {"/careers/", "/robots.txt"}):
        raise ValueError("Non-employer path")
    # Fixed hostname, redirects off, bounded read, no credentials or subrequests.
    async with client.stream("GET", root + path) as response:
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


def vebix_paths(text: str) -> list[str]:
    links = html.fromstring(text).xpath("//main//a/@href")
    paths = list(dict.fromkeys(path for path in links if VEBIX_ROLE.fullmatch(path)))
    if not 0 < len(paths) <= MAX_ROLES:
        raise ValueError("Unknown Vebix careers index layout")
    return paths


def vebix_record(path: str, text: str) -> tuple[dict, bool]:
    tree = html.fromstring(text)
    url = VEBIX_ROOT + path
    for raw in tree.xpath('//script[@type="application/ld+json"]/text()'):
        node = json.loads(raw)
        if not isinstance(node, dict) or node.get("@type") != "JobPosting":
            continue
        address = node["jobLocation"]["address"]
        title = node["title"]
        location = ", ".join(
            part
            for part in (
                address.get("addressLocality"),
                address.get("addressRegion"),
                "India",
            )
            if part
        )
        expires = datetime.fromisoformat(node["validThrough"])
        if (
            node.get("url") != url
            or not 0 < len(title) <= 160
            or address.get("addressCountry") != "IN"
            or not address.get("addressLocality")
            or expires.tzinfo is None
        ):
            raise ValueError("Unknown Vebix vacancy details")
        body = " ".join(html.fromstring(node["description"]).text_content().split())
        record = _job(VEBIX_COMPANY_ID, url, title, location, body)
        closed = expires <= datetime.now(timezone.utc) or bool(CLOSED.search(body))
        if not closed and not tree.xpath('//form[@id="apply-form"]'):
            raise ValueError("Vebix role lacks an application form")
        return record, closed
    raise ValueError("No structured Vebix vacancy found")


async def collect_vebix(*, client: httpx.AsyncClient) -> tuple[list[dict], list[dict]]:
    rules = RobotFileParser()
    rules.parse(
        (await _read(client, "/robots.txt", robots=True, root=VEBIX_ROOT)).splitlines()
    )
    delay = max(rules.crawl_delay(AGENT) or 0, rules.crawl_delay("*") or 0, 1)
    if delay > 10 or rules.request_rate(AGENT) or rules.request_rate("*"):
        raise ValueError("Employer crawl limits require review")
    if not rules.can_fetch(AGENT, VEBIX_ROOT + "/careers"):
        raise ValueError("Employer robots policy disallows careers index")
    await asyncio.sleep(delay)
    paths = vebix_paths(await _read(client, "/careers", root=VEBIX_ROOT))
    opened, closed = [], []
    for path in paths:
        if not rules.can_fetch(AGENT, VEBIX_ROOT + path):
            raise ValueError("Employer robots policy disallows role detail")
        await asyncio.sleep(delay)
        row, expired = vebix_record(path, await _read(client, path, root=VEBIX_ROOT))
        (closed if expired else opened).append(row)
    return opened, closed


async def collect_kyvo(*, client: httpx.AsyncClient) -> tuple[list[dict], list[dict]]:
    path = "/careers/"
    careers_url = KYVO_ROOT + path
    rules = RobotFileParser()
    rules.parse(
        (await _read(client, "/robots.txt", robots=True, root=KYVO_ROOT)).splitlines()
    )
    delay = max(rules.crawl_delay(AGENT) or 0, rules.crawl_delay("*") or 0, 1)
    if (
        not rules.can_fetch(AGENT, careers_url)
        or delay > 10
        or rules.request_rate(AGENT)
        or rules.request_rate("*")
    ):
        raise ValueError("Kyvo careers policy does not allow this crawl")
    await asyncio.sleep(delay)
    return kyvo_records(await _read(client, path, root=KYVO_ROOT)), []


def kyvo_records(page: str) -> list[dict]:
    tree = html.fromstring(page)
    cards = tree.xpath(
        '//article[contains(concat(" ",normalize-space(@class)," ")," careers-role ")]'
    )
    if not 0 < len(cards) <= MAX_ROLES or not tree.xpath('//form[@id="careersForm"]'):
        raise ValueError("Unknown Kyvo careers layout")
    records = []
    for card in cards:
        key = card.get("id", "")
        title = " ".join(card.xpath(".//h3/text()")).strip()
        metadata = card.xpath('.//ul[@aria-label="Role details"]/li/text()')
        if not re.fullmatch(r"role-[a-z0-9-]+", key) or not title or len(metadata) != 3:
            raise ValueError("Unknown Kyvo vacancy details")
        body = " ".join(" ".join(card.itertext()).split())
        if not card.xpath('.//a[@href="#apply"]') or CLOSED.search(body):
            continue
        base = KYVO_ROOT + "/careers/"
        # Keep the ID of the role already imported from the employer's careers page.
        stable_url = base if key == "role-ai-ml-engineer" else f"{base}#{key}"
        record = _job(
            KYVO_COMPANY_ID,
            stable_url,
            title,
            metadata[1],
            f"{body} {metadata[2]} of experience",
        )
        records.append({**record, "url": f"{base}#{key}"})
    return records


async def scan_employer_careers() -> dict:
    """Run each approved source independently; a broken snapshot cannot close a job."""
    tmlc = await run_direct_careers_discovery(apply=True)
    count = tmlc["sources_ok"]
    jobs = tmlc["jobs"]
    events = [
        {
            "message": f"{COMPANY}: {jobs} roles verified"
            if count
            else f"{COMPANY}: check failed",
            "url": ROOT + "/",
        }
    ]
    sources = (
        (VEBIX_COMPANY_ID, "Vebix Automation", VEBIX_ROOT + "/careers", collect_vebix),
        (KYVO_COMPANY_ID, "Kyvo", KYVO_ROOT + "/careers/", collect_kyvo),
    )
    for company_id, name, careers_url, collect_source in sources:
        try:
            async with httpx.AsyncClient(
                headers={"User-Agent": AGENT}, follow_redirects=False, timeout=8
            ) as client:
                opened, closed = await collect_source(client=client)
            db = supabase()
            db.table("companies").upsert(
                {
                    "id": company_id,
                    "name": name,
                    "ats_type": "unknown",
                    "source": "direct-careers",
                    "careers_url": careers_url,
                },
                on_conflict="id",
                ignore_duplicates=True,
            ).execute()
            if opened:
                now = datetime.now(timezone.utc).isoformat()
                db.table("postings").upsert(
                    [stamp_seen(job, now) for job in opened],
                    on_conflict="company_id,ats_job_id",
                ).execute()
            if closed:
                db.table("postings").update({"verification": "EXPIRED"}).eq(
                    "company_id", company_id
                ).in_("ats_job_id", [job["ats_job_id"] for job in closed]).execute()
            count += 1
            jobs += len(opened)
            events.append(
                {
                    "message": f"{name}: {len(opened)} roles verified · {len(closed)} confirmed closed",
                    "url": careers_url,
                }
            )
        except Exception as exc:
            log.warning("%s careers scan failed: %s", name, type(exc).__name__)
            events.append({"message": f"{name}: check failed", "url": careers_url})
    total = len(sources) + 1
    return {
        "status": "ok" if count == total else "partial" if count else "failed",
        "sources": total,
        "sources_ok": count,
        "jobs": jobs,
        "events": events,
    }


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
