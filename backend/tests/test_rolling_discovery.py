import json
from unittest.mock import AsyncMock

import pytest

from app.workers import rolling_discovery as discovery
from app.workers.matching import direct_careers_posting

SITE = "https://employer.example.com"
CAREERS = SITE + "/careers/"
ROLE = SITE + "/careers/ai-engineer"


def detail(*, url=ROLE, apply="/apply", extra="", expires=None):
    data = {
        "@type": "JobPosting",
        "title": "AI Engineer",
        "url": url,
        "jobLocation": {"address": {"addressLocality": "Pune"}},
        "description": "Build AI agents using Python",
        "validThrough": expires,
    }
    return (
        f'<h1>AI Engineer</h1><script type="application/ld+json">{json.dumps(data)}'
        f'</script><p>{extra}</p><a href="{apply}">Apply now</a>'
    )


def test_directory_deduplicates_by_domain_and_excludes_non_employers():
    websites = (
        SITE,
        "https://example.com",
        "https://jobs.lever.co/company",
        "https://127.0.0.1",
        "https://name@example.net",
    )
    cards = "".join(
        f'<article><div class="image"><a href="{url}">Visit Company website</a></div></article>'
        for url in websites
    )
    results = discovery.directory_leads(f'<div id="StartupsListing">{cards}</div>')
    assert [row["website"] for row in results] == [SITE + "/"]
    assert results[0]["source_url"] == discovery.DIRECTORY


def test_detail_requires_current_single_job_and_same_employer_apply_evidence():
    assert len(discovery.verified_jobs(detail(), ROLE, "company")) == 1
    assert not discovery.verified_jobs(detail(url=CAREERS), ROLE, "company")
    assert not discovery.verified_jobs(
        detail(apply="https://jobs.lever.co/apply"), ROLE, "company"
    )
    assert not discovery.verified_jobs(
        detail(extra="This position has been filled"), ROLE, "company"
    )
    assert not discovery.verified_jobs(detail(expires="2000-01-01"), ROLE, "company")


@pytest.mark.asyncio
async def test_new_employer_returns_feed_eligible_posting_with_stable_identity():
    lead = {"domain": "example.com", "website": SITE + "/", "company_name": "Company"}
    reader = AsyncMock()
    reader.read.side_effect = [
        ('<h1>Company</h1><a href="/careers/">Careers</a>', SITE + "/"),
        (f'<h1>Careers</h1><a href="{ROLE}">AI Engineer</a>', CAREERS),
        (detail(), ROLE),
    ]
    checked, postings, outcome = await discovery.inspect_lead(reader, lead)
    assert outcome == "Careers page found"
    assert checked["checked_at"]
    assert len(postings) == 1
    posting = {
        **postings[0],
        "companies": {
            "source": "direct-careers",
            "ats_type": "unknown",
            "careers_url": checked["careers_url"],
        },
    }
    assert direct_careers_posting(posting)
    assert posting["url"] == ROLE
    again = discovery.verified_jobs(detail(), ROLE, posting["company_id"])
    assert again[0]["ats_job_id"] == posting["ats_job_id"]


@pytest.mark.asyncio
async def test_follow_partner_on_next_scan_and_verify_job():
    parent = {"website": "https://incubator.org/", "domain": "incubator.org"}
    page = f'<section><h2>Portfolio companies</h2><a href="{SITE}">Employer</a><a href="{SITE}/">Employer</a><a href="https://127.0.0.1/">Private</a></section>'
    reader = AsyncMock()
    reader.read.side_effect = [(page, parent["website"]), ("", "404"), ("", "404")]
    referrals = []
    await discovery.inspect_lead(reader, parent, referrals)
    assert len(referrals) == 1
    assert referrals[0]["source_url"] == parent["website"]
    reader.read.side_effect = [
        ('<h1>Company</h1><a href="/careers/">Careers</a>', SITE + "/"),
        (f'<h1>Careers</h1><a href="{ROLE}">AI Engineer</a>', CAREERS),
        (detail(), ROLE),
    ]
    _, jobs, _ = await discovery.inspect_lead(reader, referrals[0])
    assert [job["url"] for job in jobs] == [ROLE]
