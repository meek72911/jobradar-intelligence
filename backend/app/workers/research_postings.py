"""Discover candidate employer URLs from public India jobs feeds."""

from __future__ import annotations

import asyncio
import json
import re
from urllib.parse import urlsplit

from scoutforge.extract import ATS_HOSTS, JOB_BOARDS
from scoutforge.urls import canonicalize, registrable_domain

from ..core.logging import log
from .matching import _direct_host

SOURCE_URL = "https://internscan.vercel.app/in/api/active.json"
FRESHERFLOW = "https://raw.githubusercontent.com/FresherFlow/India-Jobs-Internships/main/data/jobs.json"
_INDIA = re.compile(
    r"\b(india|pune|mumbai|chennai|bengaluru|bangalore|hyderabad|gurugram|gandhinagar|noida|delhi|kolkata|kochi|ahmedabad|thiruvananthapuram|kozhikode)\b",
    re.IGNORECASE,
)
_SHARED_HOSTS = (
    ATS_HOSTS
    | JOB_BOARDS
    | {
        "eightfold.ai",
        "keka.com",
        "darwinbox.in",
        "darwinbox.com",
        "oraclecloud.com",
        "successfactors.com",
        "successfactors.eu",
        "peoplestrong.com",
        "workdayjobs.com",
        "icims.com",
        "linkedin.com",
        "vercel.app",
        "github.io",
        "github.com",
    }
)
_GENERIC = {
    "engineer",
    "engineering",
    "intern",
    "internship",
    "associate",
    "junior",
    "the",
    "and",
}


def _tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", value.casefold()))


def posting_candidates(
    data: dict, profile: dict, source_url: str = SOURCE_URL
) -> list[dict]:
    if (
        not isinstance(data, dict)
        or (source_url == SOURCE_URL and data.get("country") != "in")
        or not isinstance(data.get("jobs"), list)
    ):
        raise ValueError("Unexpected India internship feed")
    targets = " ".join(
        value for value in profile.get("target_roles") or [] if isinstance(value, str)
    )
    wanted = _tokens(targets) - _GENERIC
    locations = {str(value).casefold() for value in profile.get("locations") or []} - {
        "india",
        "remote",
    }
    rows = {}
    for job in data["jobs"][:500]:
        if not isinstance(job, dict):
            continue
        cities = job.get("locations")
        place = (
            " ".join(str(value) for value in cities).casefold()
            if isinstance(cities, list)
            else ""
        )
        if source_url == FRESHERFLOW:
            if job.get("status") != "PUBLISHED" or not _INDIA.search(place):
                continue
            url, website = job.get("applyLink"), job.get("companyWebsite")
            if not _direct_host(website):
                continue
        else:
            if job.get("country") != "in":
                continue
            url, website = job.get("url"), ""
        title, company = job.get("title"), job.get("company")
        if not all(
            isinstance(value, str) and value.strip() for value in (title, company, url)
        ):
            continue
        host = _direct_host(url)
        if not host or len(company) > 120 or len(title) > 300 or len(url) > 2048:
            continue
        domain = registrable_domain(host)
        if domain in _SHARED_HOSTS or urlsplit(url).path.strip("/") == "":
            continue
        if website and registrable_domain(urlsplit(website).hostname or "") != domain:
            continue
        # Feeds supply leads only. Check the brand before requesting a candidate page.
        brand = "".join(re.findall(r"[a-z0-9]+", company.lower()))
        if brand not in {
            domain.split(".")[0].replace("-", ""),
            re.sub(r"[^a-z0-9]", "", domain),
        }:
            continue
        key = canonicalize(url)
        if not key or key in rows:
            continue
        title_terms = _tokens(title)
        # Specialized role families should outrank incidental overlap such as "analyst".
        focus = {"ai", "genai", "automation", "solutions", "deployed"} & wanted
        score = (
            bool(focus & title_terms),
            len(wanted & title_terms),
            any(city in place for city in locations),
        )
        rows[key] = (
            score,
            {
                "company_name": company.strip(),
                "website": website,
                "url": key,
                "title": title.strip(),
                "source_url": source_url,
            },
        )
    return [
        row for _, row in sorted(rows.values(), key=lambda pair: pair[0], reverse=True)
    ]


async def research_postings(reader, profile: dict) -> list[dict]:
    async def candidates(source_url):
        body, _ = await reader.read(source_url, source_url)
        if not body:
            raise ValueError("India jobs feed unavailable")
        return posting_candidates(json.loads(body), profile, source_url)

    sources = (FRESHERFLOW, SOURCE_URL)
    batches = await asyncio.gather(
        *(candidates(url) for url in sources), return_exceptions=True
    )
    if all(isinstance(batch, Exception) for batch in batches):
        raise ValueError("India jobs feeds unavailable")
    output = {}
    for url, batch in zip(sources, batches, strict=True):
        if isinstance(batch, BaseException):
            if isinstance(batch, asyncio.CancelledError):
                raise batch
            log.warning("Research feed failed at %s: %s", url, type(batch).__name__)
            continue
        for row in batch:
            output.setdefault(row["url"], row)
    return list(output.values())
