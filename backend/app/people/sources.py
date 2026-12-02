"""Job-source adapters for public ATS JSON APIs (Greenhouse, Lever, Ashby).
Official public job-board endpoints, fetched through SafeFetcher."""

from __future__ import annotations

import json
from typing import Protocol

from .safefetch import FetchResult


class Fetcher(Protocol):
    def get(
        self, url: str, *, robots=None, max_bytes: int = 1_000_000
    ) -> FetchResult: ...


def fetch_jobs(f: Fetcher, ats: str, slug: str) -> tuple[list[dict], str, str]:
    """-> (jobs, api_url, error). Each job: title, location, department, url, posted_at."""
    if ats == "greenhouse":
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
    elif ats == "lever":
        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    elif ats == "ashby":
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
    else:
        return [], "", "unsupported-ats"
    r = f.get(
        url, robots=False, max_bytes=8_000_000
    )  # documented public APIs intended for programmatic use
    if not r.ok:
        return [], url, r.error or f"http-{r.status}"
    try:
        data = json.loads(r.text)
    except ValueError:
        return [], url, "bad-json"
    out: list[dict] = []
    if ats == "greenhouse":
        for j in data.get("jobs", []) if isinstance(data, dict) else []:
            out.append(
                {
                    "title": j.get("title", ""),
                    "location": (j.get("location") or {}).get("name", ""),
                    "department": "",
                    "url": j.get("absolute_url", ""),
                    "posted_at": j.get("updated_at", ""),
                }
            )
    elif ats == "lever":
        for j in data if isinstance(data, list) else []:
            c = j.get("categories") or {}
            locs = c.get("allLocations") or [c.get("location", "")]
            out.append(
                {
                    "title": j.get("text", ""),
                    "location": "; ".join(x for x in locs if x),
                    "department": c.get("team", "") or c.get("department", ""),
                    "url": j.get("hostedUrl", ""),
                    "posted_at": str(j.get("createdAt", "")),
                }
            )
    else:
        for j in data.get("jobs", []) if isinstance(data, dict) else []:
            out.append(
                {
                    "title": j.get("title", ""),
                    "location": j.get("location", ""),
                    "department": j.get("department", ""),
                    "url": j.get("jobUrl", ""),
                    "posted_at": j.get("publishedAt", ""),
                }
            )
    return [j for j in out if j["title"] and j["url"].startswith("http")], url, ""
