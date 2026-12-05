"""Verify role-specific public leads on the employer's own host."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import NAMESPACE_URL, uuid5

from lxml import html

from scoutforge.urls import canonicalize, registrable_domain, same_site

from ..lib.canonical import stamp_seen
from .direct_careers import CLOSED
from .matching import _direct_host


def _job_evidence(tree):
    from .rolling_discovery import _job_nodes

    for block in tree.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            document = json.loads(block)
        except ValueError:
            continue
        yield from _job_nodes(document)


def _same_organization(page, url, company):
    for node in _job_evidence(html.fromstring(page)):
        org = node.get("hiringOrganization")
        if (
            not isinstance(org, dict)
            or str(org.get("name", "")).casefold().strip() != company.casefold().strip()
        ):
            continue
        for key in ("url", "sameAs"):
            links = org.get(key, [])
            for link in links if isinstance(links, list) else [links]:
                if (
                    isinstance(link, str)
                    and _direct_host(link)
                    and same_site(link, url)
                ):
                    return True
    return False


def _expired_detail(tree, title, url):
    for node in _job_evidence(tree):
        if str(node.get("title") or "").strip().casefold() != title.casefold():
            continue
        if canonicalize(str(node.get("url") or url), base=url) != canonicalize(url):
            continue
        try:
            expires = datetime.fromisoformat(
                str(node["validThrough"]).replace("Z", "+00:00")
            )
        except (ValueError, KeyError):
            continue
        if expires.date() < datetime.now(timezone.utc).date():
            return True
    return False


async def _verify_hint(reader, hint, db):
    from .rolling_discovery import _EXCLUDED, verified_jobs

    url = hint["url"]
    name = hint["company_name"]
    host = _direct_host(url)
    domain = registrable_domain(host or "")
    website = hint.get("website")
    if (
        not host
        or domain in _EXCLUDED
        or not name
        or (website and (not _direct_host(website) or not same_site(website, url)))
    ):
        return 0, "Employer domain unconfirmed"
    page, final = await reader.read(url, website or url)
    if not page:
        return 0, final
    if not _direct_host(final) or not same_site(url, final):
        return 0, "Employer domain changed"
    company_id = str(uuid5(NAMESPACE_URL, "jobradar:direct-careers:" + domain))
    companies = (
        db.table("companies")
        .select("name,careers_url,source")
        .eq("id", company_id)
        .limit(1)
        .execute()
        .data
    )
    if companies:
        stored = companies[0]
        if stored.get("source") != "direct-careers" or _direct_host(
            stored.get("careers_url")
        ) != _direct_host(final):
            return 0, "Different careers host requires review"
        name = stored["name"]
    elif not website and not _same_organization(page, final, name):
        return 0, "Employer ownership unconfirmed"
    canonical = canonicalize(final)
    jobs = verified_jobs(page, final, company_id)
    if not jobs:
        tree = html.fromstring(page)
        title = " ".join(tree.xpath("//h1//text()")).strip()
        if title.casefold() == hint["title"].strip().casefold() and (
            CLOSED.search(
                " ".join(
                    tree.xpath("//main//text()[not(parent::script or parent::style)]")
                )
            )
            or _expired_detail(tree, title, final)
        ):
            db.table("postings").update({"verification": "EXPIRED"}).eq(
                "company_id", company_id
            ).eq("url", canonical).execute()
            return 0, "Employer confirms closure"
        return 0, "Open role unconfirmed"
    if not companies:
        db.table("companies").upsert(
            {
                "id": company_id,
                "name": name,
                "source": "direct-careers",
                "ats_type": "unknown",
                "careers_url": final,
            },
            on_conflict="id",
            ignore_duplicates=True,
        ).execute()
    now = datetime.now(timezone.utc).isoformat()
    db.table("postings").upsert(
        [stamp_seen(job, now) for job in jobs], on_conflict="company_id,ats_job_id"
    ).execute()
    return len(jobs), "Employer vacancy verified"


def _select_hints(ordered, history, due):
    # Python's stable sort preserves the profile ranking within the unseen group.
    ordered = sorted(
        ordered,
        key=lambda hint: (
            hint["url"] in history,
            history.get(hint["url"], {}).get("checked_at", ""),
        ),
    )
    if due:
        oldest = due[0]["hint"]
        return [oldest, *(item for item in ordered if item["url"] != oldest["url"])][:4]
    return ordered[:4]


async def check_research_postings(reader, profile, db):
    from .research_postings import research_postings

    hints = await research_postings(reader, profile)
    distinct = {}
    for item in hints:
        key = canonicalize(item["url"])
        if key and key not in distinct:
            distinct[key] = {**item, "url": key}
    table = "job_research_checks"
    history = {}
    urls = list(distinct)
    for start in range(0, len(urls), 12):
        rows = (
            db.table(table)
            .select("url,checked_at,monitoring")
            .in_("url", urls[start : start + 12])
            .execute()
            .data
            or []
        )
        history.update((row["url"], row) for row in rows)
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    due = (
        db.table(table)
        .select("url,checked_at,monitoring,hint")
        .eq("monitoring", True)
        .lte("checked_at", cutoff)
        .order("checked_at")
        .limit(1)
        .execute()
        .data
        or []
    )
    history.update((row["url"], row) for row in due)
    selected = _select_hints(list(distinct.values()), history, due)

    async def check(hint):
        try:
            async with asyncio.timeout(12):
                return await _verify_hint(reader, hint, db)
        except TimeoutError:
            return 0, "Employer check timed out"
        except (ValueError, TypeError):
            return 0, "Employer evidence unreadable"

    outcomes = await asyncio.gather(*(check(hint) for hint in selected))
    events = [
        {
            "message": f"Job research: {len(distinct)} distinct posting leads; {len(selected)} selected"
        }
    ]
    checked_at = datetime.now(timezone.utc).isoformat()
    attempts = []
    for hint, (found, reason) in zip(selected, outcomes, strict=True):
        monitoring = bool(found) or (
            reason != "Employer confirms closure"
            and history.get(hint["url"], {}).get("monitoring", False)
        )
        attempts.append(
            {
                "url": hint["url"],
                "checked_at": checked_at,
                "outcome": reason,
                "monitoring": monitoring,
                "hint": hint,
            }
        )
        events.append(
            {
                "message": f"{hint['company_name']} · {hint['title']}: {reason}",
                "url": hint["url"],
                "source_url": hint["source_url"],
            }
        )
    if attempts:
        db.table(table).upsert(attempts, on_conflict="url").execute()
    return {
        "events": events,
        "research_checked": len(selected),
        "discovered_jobs": sum(count for count, _ in outcomes),
    }
