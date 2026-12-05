"""Rotate through public incubator leads and verify jobs on employer sites."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit
from uuid import NAMESPACE_URL, uuid5

from lxml import etree, html

from scoutforge.extract import ATS_HOSTS, JOB_BOARDS, extract
from scoutforge.fetcher import Fetcher, HostGate
from scoutforge.robots import RobotsCache
from scoutforge.urls import canonicalize, is_ip_literal, registrable_domain, same_site

from ..core.supabase import supabase
from ..lib.canonical import stamp_seen
from .direct_careers import CLOSED, _job
from .employer_html import mail_application_job
from .employer_research import check_research_postings
from .github_employers import github_leads

DIRECTORY = "https://www.venturecenter.co.in/startups-and-success-stories/startups"
LEADS = "job_scan_employer_leads"
_BATCH = 6
_CAREER = re.compile(
    r"(?:^|/)(?:careers?|jobs|join-us|join-our-team|open-positions)(?:/|$)",
    re.IGNORECASE,
)
_APPLY = re.compile(
    r"\b(?:apply (?:now|here|for)|submit (?:an? )?application)\b", re.IGNORECASE
)
_AI = re.compile(
    r"\b(?:generative ai|machine learning|artificial intelligence|ai[- ]powered|ai|software|analytics|automation)\b",
    re.IGNORECASE,
)
_EXCLUDED = (
    JOB_BOARDS
    | ATS_HOSTS
    | {
        "tmlc.in",
        "vebixautomation.com",
        "kyvo-ai.com",
        "linkedin.com",
        "facebook.com",
        "instagram.com",
        "youtube.com",
        "github.com",
        "google.com",
        "x.com",
        "twitter.com",
        "venturecenter.co.in",
    }
)


def directory_leads(page: str) -> list[dict]:
    tree = html.fromstring(page)
    leads = {}
    for card in tree.xpath('//*[@id="StartupsListing"]/article'):
        for anchor in card.xpath('./div[contains(@class,"image")]/a[@href]'):
            label = " ".join(anchor.text_content().split())
            if not label.startswith("Visit ") or not label.endswith(" website"):
                continue
            raw = anchor.get("href")
            try:
                parts = urlsplit(raw)
                hostname = parts.hostname or ""
                if (
                    not hostname
                    or parts.scheme not in {"http", "https"}
                    or parts.username
                    or parts.password
                    or parts.port
                ):
                    continue
                domain = registrable_domain(hostname)
            except ValueError:
                continue
            if "." not in domain or is_ip_literal(hostname) or domain in _EXCLUDED:
                continue
            name = label.removeprefix("Visit ").removesuffix(" website").strip(" :")
            if not name or len(name) > 120:
                continue
            leads.setdefault(
                domain,
                {
                    "domain": domain,
                    "company_name": name,
                    "website": f"https://{hostname}/",
                    "source_url": DIRECTORY,
                    "priority": min(10, len(_AI.findall(card.text_content()))),
                },
            )
    return list(leads.values())[:250]


def linked_employers(page: str, source_url: str) -> list[dict]:
    """Collect external company links only from explicitly labeled partner/portfolio sections."""
    records = {}
    tree = html.fromstring(page)
    for section in tree.xpath("//section | //article | //main"):
        headings = section.xpath("./h1 | ./h2 | ./h3 | ./header/h2")
        if not any(
            re.search(
                r"\b(our partners|portfolio companies|our startups|cohort members|our portfolio)\b",
                heading.text_content(),
                re.IGNORECASE,
            )
            for heading in headings
        ):
            continue
        for anchor in section.xpath(
            ".//a[@href and not(ancestor::nav or ancestor::footer)]"
        ):
            try:
                url = urljoin(source_url, anchor.get("href"))
                parts = urlsplit(url)
                host = parts.hostname or ""
                domain = registrable_domain(host)
                if (
                    parts.scheme != "https"
                    or parts.netloc.lower() != host
                    or parts.path not in {"", "/"}
                    or parts.query
                    or parts.fragment
                    or "." not in domain
                    or is_ip_literal(host)
                    or domain in _EXCLUDED
                    or same_site(source_url, url)
                ):
                    continue
            except ValueError:
                continue
            label = (
                " ".join(anchor.text_content().split())
                or " ".join(anchor.xpath(".//img/@alt")).strip()
            )
            if not 2 <= len(label) <= 120:
                continue
            if label.lower() in {"visit website", "website", "learn more", "read more"}:
                label = domain
            records.setdefault(
                domain,
                {
                    "domain": domain,
                    "company_name": label,
                    "website": f"https://{host}/",
                    "source_url": source_url,
                    "priority": 1,
                },
            )
            if len(records) == 10:
                return list(records.values())
    return list(records.values())


class EmployerReader:
    def __init__(self, fetcher: Fetcher):
        self.fetcher = fetcher
        self.robots = RobotsCache()

    async def allowed(self, url: str) -> bool:
        origin = self.robots.origin(url)
        if not self.robots.known(origin):

            async def robots_redirect(target: str) -> bool:
                return urlsplit(target).scheme == "https" and same_site(url, target)

            async def fetch_robots():
                return await self.fetcher.fetch(
                    origin + "/robots.txt",
                    max_bytes=500 * 1024,
                    max_redirects=2,
                    robots_ok=robots_redirect,
                )

            response = await fetch_robots()
            status = response.status if not response.error else None
            self.robots.set_from(origin, status, response.body)
            if not self.robots.known(origin) and status != 429:
                await asyncio.sleep(1)
                response = await fetch_robots()
                self.robots.set_from(
                    origin,
                    response.status if not response.error else None,
                    response.body,
                )
        delay = self.robots.crawl_delay(url)
        if delay:
            if delay > 5:
                return False
            self.fetcher.gate.set_delay(urlsplit(origin).netloc.lower(), delay)
        return self.robots.allowed(url)

    async def read(self, url: str, website: str) -> tuple[str, str]:
        async def allowed_redirect(target: str) -> bool:
            return (
                urlsplit(target).scheme == "https"
                and urlsplit(target).netloc == urlsplit(target).hostname
                and same_site(website, target)
                and await self.allowed(target)
            )

        if not await allowed_redirect(url):
            return "", "robots blocked or unavailable"
        res = await self.fetcher.fetch(url, robots_ok=allowed_redirect, max_redirects=2)
        if res.error or res.status != 200 or not res.body:
            return "", f"fetch failed ({res.status})" if res.status else "fetch failed"
        return res.body, res.final_url


def _job_nodes(value):
    if isinstance(value, list):
        for item in value:
            yield from _job_nodes(item)
    elif isinstance(value, dict):
        kind = value.get("@type")
        if kind == "JobPosting" or isinstance(kind, list) and "JobPosting" in kind:
            yield value
        yield from _job_nodes(value.get("@graph"))


def verified_jobs(page: str, url: str, company_id: str) -> list[dict]:
    if not page:
        return []
    tree = html.fromstring(page)
    if CLOSED.search(tree.text_content()):
        return []
    if len(tree.xpath("//h1")) != 1:
        if tree.xpath('//script[@type="application/ld+json"]'):
            return []
        return mail_application_job(tree, url, company_id)
    heading = " ".join(tree.xpath("//h1")[0].text_content().lower().split())
    extracted = [job for job in extract(url, page).jobs if job.method == "jsonld"]
    records = []
    has_structured_job = False
    for block in tree.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            decoded = json.loads(block)
        except ValueError:
            continue
        for node in _job_nodes(decoded):
            has_structured_job = True
            expires = str(node.get("validThrough") or "")
            if expires:
                try:
                    date = datetime.fromisoformat(expires.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if date.date() < datetime.now(timezone.utc).date():
                    continue
            for job in extracted:
                if (
                    job.title != node.get("title")
                    or " ".join(job.title.lower().split()) not in heading
                ):
                    continue
                if (
                    not job.location
                    or canonicalize(url) != job.apply_url
                    or CLOSED.search(job.description)
                ):
                    continue
                if not any(
                    _APPLY.search(link.text_content())
                    and same_site(url, urljoin(url, link.get("href", "")))
                    and link.get("href", "").strip("# ")
                    and urlsplit(urljoin(url, link.get("href", ""))).scheme == "https"
                    for link in tree.xpath("//a[@href]")
                ) and not (node.get("directApply") is True and tree.xpath("//form")):
                    continue
                records.append(
                    _job(
                        company_id,
                        canonicalize(url),
                        job.title,
                        job.location,
                        job.description,
                    )
                )
    if has_structured_job:
        return records[:1]
    mailed = mail_application_job(tree, url, company_id)
    if mailed:
        return mailed

    # Require the employer to tie its application action to this particular role.
    path = urlsplit(url).path.rstrip("/")
    title = " ".join(tree.xpath("//h1")[0].text_content().split())
    slug = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")
    if not slug or not re.fullmatch(
        r"/(?:jobs?|careers?|openings|positions)/" + re.escape(slug),
        path,
        re.IGNORECASE,
    ):
        return []
    main = tree.xpath("//main[.//h1] | //article[.//h1 and not(ancestor::main)]")
    if len(main) != 1:
        return []
    for hidden in main[0].xpath(
        ".//script | .//style | .//template | .//noscript | .//*[@hidden or @aria-hidden='true']"
    ):
        hidden.drop_tree()
    text = " ".join(" ".join(main[0].itertext()).split())
    if (
        len(text) < 160
        or CLOSED.search(text)
        or not re.search(
            r"\b(requirements|qualifications|responsibilities)\b", text, re.IGNORECASE
        )
    ):
        return []
    locations = []
    for item in main[0].xpath(".//p | .//li | .//dd | .//span[not(*)]"):
        label = " ".join(item.text_content().split())
        match = re.fullmatch(
            r"(?:job |work )?location\s*:\s*(.{2,100})", label, re.IGNORECASE
        )
        if match:
            locations.append(match.group(1))
    if len(set(locations)) != 1:
        return []
    apply_url = canonicalize(url).split("?", 1)[0].rstrip("/") + "/apply"
    for link in main[0].xpath(".//a[@href]"):
        if (
            _APPLY.search(link.text_content())
            and canonicalize(urljoin(url, link.get("href"))) == apply_url
        ):
            return [_job(company_id, canonicalize(url), title, locations[0], text)]
    return []


def sitemap_details(body: str, careers_url: str) -> list[str]:
    if not body:
        return []
    try:
        root = etree.fromstring(
            body.encode(),
            parser=etree.XMLParser(
                resolve_entities=False, load_dtd=False, no_network=True
            ),
        )
    except etree.XMLSyntaxError:
        return []
    details = []
    for entry in root.findall("{*}url/{*}loc"):
        url = (entry.text or "").strip()
        try:
            parsed = urlsplit(url)
            if (
                parsed.scheme == "https"
                and parsed.netloc == urlsplit(careers_url).netloc
                and _CAREER.search(parsed.path)
                and parsed.path.rstrip("/").count("/") >= 2
                and canonicalize(url) != canonicalize(careers_url)
            ):
                details.append(url)
        except ValueError:
            continue
    return list(dict.fromkeys(details))


def research_priority(text: str, profile: dict) -> tuple[int, int]:
    """Choose likely role links first, leaving final eligibility to the verifier and matcher."""
    words = set(re.findall(r"[a-z0-9]+", text.casefold()))
    target = set(
        re.findall(r"[a-z0-9]+", " ".join(profile.get("target_roles") or []).casefold())
    )
    target -= {"of", "and", "the", "to"}
    early = str(profile.get("seniority") or "").casefold()
    penalty = bool(
        early in {"entry", "junior", "intern", "entry-level"}
        and words.intersection({"senior", "staff", "principal", "director"})
    )
    return -int(penalty), len(words & target)


async def inspect_lead(
    reader: EmployerReader,
    lead: dict,
    referrals: list | None = None,
    profile: dict | None = None,
) -> tuple[dict, list[dict], str]:
    website = lead["website"]
    updated = {**lead, "checked_at": datetime.now(timezone.utc).isoformat()}
    company_id = str(uuid5(NAMESPACE_URL, "jobradar:direct-careers:" + lead["domain"]))
    try:
        async with asyncio.timeout(16):
            homepage, final = await reader.read(website, website)
            if not homepage:
                return updated, [], final
            if referrals is not None:
                referrals.extend(linked_employers(homepage, final))
                for link, label in extract(final, homepage).links:
                    if label.casefold().strip() not in {
                        "portfolio",
                        "our portfolio",
                        "portfolio companies",
                        "our startups",
                        "cohort members",
                    }:
                        continue
                    if not same_site(final, link) or link.rstrip("/") == final.rstrip(
                        "/"
                    ):
                        continue
                    try:
                        async with asyncio.timeout(3):
                            portfolio, evidence = await reader.read(link, website)
                            if portfolio:
                                referrals.extend(linked_employers(portfolio, evidence))
                    except TimeoutError:
                        pass
                    break
            career_links = [
                url
                for url in extract(final, homepage).careers_links
                if same_site(final, url)
            ]
            paths = [
                lead.get("careers_url"),
                *career_links,
                urljoin(final, "/careers"),
                urljoin(final, "/jobs"),
            ]
            candidates = list(dict.fromkeys(path for path in paths if path))
            visited = set()
            sitemap_checked = False
            found_careers = False
            detail_budget = 3
            while candidates and len(visited) < 3:
                candidate = candidates.pop(0)
                key = canonicalize(candidate)
                if key in visited:
                    continue
                visited.add(key)
                page, careers_url = await reader.read(candidate, website)
                if not page or canonicalize(careers_url) == canonicalize(final):
                    continue
                found_careers = True
                updated["careers_url"] = careers_url
                extracted = extract(careers_url, page)
                # Some employers put the openings index one hop below a recruiting landing page.
                next_indexes = [
                    link
                    for link in extracted.careers_links
                    if same_site(careers_url, link)
                    and canonicalize(link) not in visited
                    and canonicalize(link) != canonicalize(final)
                ]
                candidates[0:0] = next_indexes
                jobs = verified_jobs(page, careers_url, company_id)
                details = [
                    link
                    for link, _ in extracted.links
                    if same_site(careers_url, link)
                    and _CAREER.search(urlsplit(link).path)
                    and urlsplit(link).path.rstrip("/").count("/") >= 2
                    and link.rstrip("/") != careers_url.rstrip("/")
                ]
                if (
                    not details
                    and not jobs
                    and not next_indexes
                    and not sitemap_checked
                ):
                    sitemap_checked = True
                    sitemap, _ = await reader.read(
                        urljoin(careers_url, "/sitemap.xml"), website
                    )
                    details = sitemap_details(sitemap, careers_url)
                labels = dict(extracted.links)
                details.sort(
                    key=lambda link: research_priority(
                        f"{urlsplit(link).path} {labels.get(link, '')}", profile or {}
                    ),
                    reverse=True,
                )
                for detail in details[:detail_budget]:
                    detail_budget -= 1
                    body, final_detail = await reader.read(detail, website)
                    if (
                        body
                        and urlsplit(final_detail).hostname
                        == urlsplit(careers_url).hostname
                    ):
                        jobs.extend(verified_jobs(body, final_detail, company_id))
                if jobs:
                    return (
                        updated,
                        list({job["ats_job_id"]: job for job in jobs}.values()),
                        "Careers page found",
                    )
            if found_careers:
                return updated, [], "Careers page found"
    except TimeoutError:
        return updated, [], "Employer check timed out"
    return updated, [], "No employer-owned careers page verified"


async def discover_employers(profile: dict | None = None) -> dict:
    db = supabase()
    events = []
    async with Fetcher(
        concurrency=_BATCH, per_host=1, timeout=5, gate=HostGate(per_host=1)
    ) as fetcher:
        reader = EmployerReader(fetcher)
        # Independent sources share the network gate and cannot cancel a healthy source.
        source_results = await asyncio.gather(
            reader.read(DIRECTORY, DIRECTORY),
            asyncio.wait_for(github_leads(reader), timeout=16),
            asyncio.wait_for(
                check_research_postings(reader, profile or {}, db), timeout=30
            ),
            return_exceptions=True,
        )
        directory, github, research = source_results
        page, result = (
            ("", "source unavailable")
            if isinstance(directory, Exception)
            else directory
        )
        if isinstance(research, Exception):
            research = {
                "events": [
                    {
                        "message": f"Job-link research unavailable ({type(research).__name__})"
                    }
                ]
            }
        events.extend(research.get("events", []))
        new_leads = 0
        leads = directory_leads(page) if page else []
        if leads:
            inserted = (
                db.table(LEADS)
                .upsert(leads, on_conflict="domain", ignore_duplicates=True)
                .execute()
            )
            new_leads = len(inserted.data or [])
            events.append(
                {
                    "message": f"Venture Center directory: {len(leads)} employer leads, {new_leads} new",
                    "url": DIRECTORY,
                }
            )
        else:
            events.append(
                {
                    "message": f"Venture Center directory: {result if not page else 'no employer links recognized'}; checking saved leads",
                    "url": DIRECTORY,
                }
            )
        if isinstance(github, Exception):
            events.append(
                {
                    "message": f"GitHub employer search unavailable ({type(github).__name__})"
                }
            )
        elif github:
            added = (
                db.table(LEADS)
                .upsert(github, on_conflict="domain", ignore_duplicates=True)
                .execute()
                .data
                or []
            )
            new_leads += len(added)
            events.append(
                {
                    "message": f"GitHub Pune organizations: {len(github)} employer leads, {len(added)} new"
                }
            )
            events.extend(
                {
                    "message": f"Discovered employer: {lead['company_name']}",
                    "url": lead["source_url"],
                }
                for lead in added
            )
        else:
            events.append(
                {
                    "message": "GitHub search found no eligible employer websites in this batch"
                }
            )
        queue = (
            db.table(LEADS)
            .select("*")
            .order("checked_at", nullsfirst=True)
            .order("priority", desc=True)
            .order("domain")
            .limit(_BATCH)
            .execute()
            .data
            or []
        )
        referrals = []
        results = await asyncio.gather(
            *(inspect_lead(reader, lead, referrals, profile) for lead in queue),
            return_exceptions=True,
        )
    if referrals:
        unique = {lead["domain"]: lead for lead in referrals}
        added = (
            db.table(LEADS)
            .upsert(list(unique.values()), on_conflict="domain", ignore_duplicates=True)
            .execute()
            .data
            or []
        )
        new_leads += len(added)
        for lead in added:
            events.append(
                {
                    "message": f"Queued {lead['domain']} from a linked company page",
                    "url": lead["source_url"],
                }
            )
    verified = research.get("discovered_jobs", 0)
    career_pages = 0
    for lead, outcome in zip(queue, results, strict=True):
        if isinstance(outcome, BaseException):
            db.table(LEADS).update(
                {"checked_at": datetime.now(timezone.utc).isoformat()}
            ).eq("domain", lead["domain"]).execute()
            events.append(
                {
                    "message": f"{lead['company_name']}: check failed",
                    "url": lead["website"],
                }
            )
            continue
        updated, jobs, outcome_label = outcome
        db.table(LEADS).upsert(updated, on_conflict="domain").execute()
        careers_url = updated.get("careers_url")
        if outcome_label == "Careers page found":
            career_pages += 1
        if jobs:
            now = datetime.now(timezone.utc).isoformat()
            db.table("companies").upsert(
                {
                    "id": jobs[0]["company_id"],
                    "name": lead["company_name"],
                    "source": "direct-careers",
                    "ats_type": "unknown",
                    "careers_url": careers_url,
                },
                on_conflict="id",
                ignore_duplicates=True,
            ).execute()
            db.table("postings").upsert(
                [stamp_seen(job, now) for job in jobs],
                on_conflict="company_id,ats_job_id",
            ).execute()
            verified += len(jobs)
        events.append(
            {
                "message": f"{lead['company_name']}: {outcome_label} · {len(jobs)} roles verified",
                "url": careers_url or lead["website"],
            }
        )
    return {
        "events": events,
        "new_employer_leads": new_leads,
        "leads_checked": len(queue),
        "careers_found": career_pages,
        "discovered_jobs": verified,
        "research_checked": research.get("research_checked", 0),
        "discovery_failed": not (
            leads
            or (isinstance(github, list) and github)
            or research.get("research_checked")
        ),
    }
