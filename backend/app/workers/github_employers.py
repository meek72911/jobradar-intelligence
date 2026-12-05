"""Discover Pune organizations from their self-published GitHub profiles."""

import asyncio
import json
import logging
import re
from time import time
from urllib.parse import urlencode, urlsplit

from scoutforge.extract import ATS_HOSTS, JOB_BOARDS
from scoutforge.urls import is_ip_literal, normalize_host, registrable_domain

_API = "https://api.github.com"
_SEARCH = {
    "q": "type:org location:Pune repos:>=3 followers:>=2",
    "sort": "followers",
    "order": "desc",
    "per_page": 100,
}
_EXCLUDED = (
    JOB_BOARDS
    | ATS_HOSTS
    | {
        "github.com",
        "linkedin.com",
        "twitter.com",
        "x.com",
        "facebook.com",
        "instagram.com",
        "linktr.ee",
        "youtube.com",
        "google.com",
        "discord.gg",
        "bit.ly",
        "t.co",
        "notion.so",
        "medium.com",
    }
)
_NAME = re.compile(r"[a-z\d][a-z\d-]{0,38}", re.IGNORECASE)
_COMMUNITY = re.compile(
    r"\b(student|college|campus|university|community|meetup|chapter|hackathon|club)\b",
    re.IGNORECASE,
)
_TECH = re.compile(
    r"\b(ai|machine learning|analytics|automation|software|solutions|engineering|technology|technologies|labs)\b",
    re.IGNORECASE,
)


async def _get(reader, url):
    body, _ = await reader.read(url, _API)
    if not body:
        raise RuntimeError("GitHub organization search unavailable")
    data = json.loads(body)
    if not isinstance(data, dict) or "message" in data:
        raise ValueError("Unexpected GitHub API response")
    return data


def _lead(org, login):
    if (
        org.get("type") != "Organization"
        or str(org.get("login")).lower() != login.lower()
    ):
        return None
    if not re.search(r"\bpune\b", str(org.get("location") or ""), re.IGNORECASE):
        return None
    name = (org.get("name") or login).strip()
    text = " ".join([name, login.replace("-", " "), org.get("description") or ""])
    if _COMMUNITY.search(text):
        return None
    raw = (org.get("blog") or "").strip()
    if not raw or any(c.isspace() for c in raw):
        return None
    try:
        parts = urlsplit(raw if "://" in raw else "https://" + raw)
        host = normalize_host(parts.hostname or "")
        domain = registrable_domain(host)
        if (
            parts.scheme not in {"http", "https"}
            or parts.username is not None
            or parts.password is not None
            or parts.port is not None
            or parts.query
            or parts.fragment
            or parts.path not in ("", "/")
            or "." not in domain
            or is_ip_literal(host)
            or domain in _EXCLUDED
            or host.endswith((".github.io", ".local", ".internal"))
        ):
            return None
    except ValueError:
        return None
    return {
        "domain": domain,
        "company_name": name[:120],
        "website": f"https://{host}/",
        "source_url": f"https://github.com/{login}",
        "priority": 3 + int(bool(_TECH.search(text))),
    }


async def github_leads(reader):
    """Inspect up to four organizations per tick, with six API calls and a time limit."""
    leads = {}
    try:
        async with asyncio.timeout(18):
            query = f"{_API}/search/users?{urlencode(_SEARCH)}"
            data = await _get(reader, query)
            count = min(1000, int(data["total_count"]))
            if not count:
                return []
            offset = (int(time() // 900) % ((count + 3) // 4)) * 4
            page, start = divmod(offset, 100)
            if page:
                data = await _get(reader, f"{query}&page={page + 1}")
            items = data.get("items")
            if not isinstance(items, list):
                raise TypeError("Missing GitHub organization results")
            for item in items[start : start + 4]:
                login = item.get("login") or ""
                if item.get("type") != "Organization" or not _NAME.fullmatch(login):
                    continue
                org = await _get(reader, f"{_API}/orgs/{login}")
                lead = _lead(org, login)
                if lead:
                    leads.setdefault(lead["domain"], lead)
    except (RuntimeError, TimeoutError, ValueError, TypeError, KeyError):
        if not leads:
            raise
        logging.getLogger(__name__).warning(
            "GitHub search interrupted; keeping %d leads", len(leads)
        )
    return list(leads.values())
