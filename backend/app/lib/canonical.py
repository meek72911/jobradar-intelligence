"""P2: company-first discovery. Detect ATS from careers URL, harvest sitemaps +
JSON-LD JobPosting blocks, canonicalize duplicates, verify, version content.
Fetch order (§7): public API > ATS feed > sitemap > structured data > page > light HTML."""

from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import urljoin

# ATS registry: hostname fragment -> (ats_type, board-token extractor) (§4).
ATS_PATTERNS = [
    ("myworkdayjobs.com", "workday"),
    ("boards.greenhouse.io", "greenhouse"),
    ("job-boards.greenhouse.io", "greenhouse"),
    ("jobs.lever.co", "lever"),
    ("jobs.ashbyhq.com", "ashby"),
    ("jobs.smartrecruiters.com", "smartrecruiters"),
    ("workable.com", "workable"),
    ("recruitee.com", "recruitee"),
    ("bamboohr.com", "bamboohr"),
    ("jobvite.com", "jobvite"),
    ("breezy.hr", "breezy"),
    ("jobs.jobvite.com", "jobvite"),
]


def detect_ats(url: str) -> dict:
    """Company careers URL -> {ats_type, board_hint}. Pure; unknown stays unknown."""
    host = (url or "").lower()
    for frag, ats in ATS_PATTERNS:
        if frag in host:
            m = re.search(
                r"(?:boards\.greenhouse\.io|job-boards\.greenhouse\.io|jobs\.lever\.co|jobs\.ashbyhq\.com)/([^/?#]+)",
                host,
            )
            return {"ats_type": ats, "board_hint": m.group(1) if m else None}
    return {"ats_type": "unknown", "board_hint": None}


def sitemap_job_urls(sitemap_xml: str, base_url: str = "") -> list[str]:
    """Pull likely job-detail URLs from a sitemap (leaf pages only, never list pages)."""
    urls = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", sitemap_xml or "")
    out = []
    for u in urls:
        u = u.strip()
        if (
            re.search(r"/job[s]?/|/position|/opening|/careers/.+/.+", u, re.IGNORECASE)
            and "?" not in u
        ):
            out.append(urljoin(base_url, u))
    return sorted(set(out))


def extract_jobposting_ld(html: str) -> list[dict]:
    """JSON-LD JobPosting blocks -> normalized stubs. The universal fallback (§7.4)."""
    out = []
    for m in re.finditer(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html or "",
        re.DOTALL | re.IGNORECASE,
    ):
        try:
            data = json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph", [item])
            for node in graph if isinstance(graph, list) else [graph]:
                if isinstance(node, dict) and node.get("@type") == "JobPosting":
                    out.append(normalize_ld(node))
    return out


def normalize_ld(node: dict) -> dict:
    org = node.get("hiringOrganization") or {}
    loc = node.get("jobLocation") or {}
    addr = loc.get("address") or {} if isinstance(loc, dict) else {}
    salary = node.get("baseSalary") or {}
    sval = salary.get("value") or {} if isinstance(salary, dict) else {}
    remote = node.get("jobLocationType") == "TELECOMMUTE"
    return {
        "title": node.get("title", ""),
        "employer": org.get("name", "") if isinstance(org, dict) else "",
        "location": ", ".join(
            filter(
                None,
                [
                    addr.get("addressLocality", ""),
                    addr.get("addressRegion", ""),
                    addr.get("addressCountry", ""),
                ],
            )
        )
        or ("Remote" if remote else ""),
        "remote": remote,
        "salary_min": sval.get("minValue"),
        "salary_max": sval.get("maxValue"),
        "posted_at": node.get("datePosted"),
        "description": re.sub(r"<[^>]+>", " ", node.get("description") or "")[:4000],
    }


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode()).hexdigest()[:32]


def stamp_seen(row: dict, now_iso: str) -> dict:
    """§19-20: every sighting refreshes seen/verified timestamps + content hash."""
    jd = row.get("jd_text") or ""
    return {
        **row,
        "last_seen_at": now_iso,
        "last_verified_at": now_iso,
        "content_hash": content_hash(jd),
        "verification": "VERIFIED",
    }


def canonical_key(posting: dict) -> str:
    """Dedup key (§12): requisition > ATS id > normalized employer+title+location."""
    for k in ("requisition_id", "ats_job_id"):
        if posting.get(k):
            return f"{posting.get('ats_type', '?')}:{posting[k]}"
    norm = lambda s: re.sub(r"\s+", " ", str(s or "").lower().strip())
    return "fuzzy:" + content_hash(
        "|".join(
            [
                norm(posting.get("employer") or posting.get("company")),
                norm(posting.get("title")),
                norm(posting.get("location")),
            ]
        )
    )


def verification_state(posting: dict, checks: dict) -> str:
    """VERIFIED / RECENTLY_VERIFIED / STALE / UNCERTAIN / EXPIRED (§14)."""
    if checks.get("expired"):
        return "EXPIRED"
    if not checks.get("employer_ok"):
        return "UNCERTAIN"
    age_h = checks.get("verified_hours_ago", 10**9)
    if age_h <= 1:
        return "VERIFIED"
    if age_h <= 24:
        return "RECENTLY_VERIFIED"
    return "STALE"


def version_changed(old_hash: str | None, jd_text: str) -> tuple[bool, str]:
    """§15: content hashes catch salary/location/requirement edits."""
    new = content_hash(jd_text)
    return (old_hash != new, new)
