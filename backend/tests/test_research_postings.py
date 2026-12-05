from unittest.mock import AsyncMock

import pytest

from app.workers.research_postings import (
    SOURCE_URL,
    posting_candidates,
    research_postings,
)


def test_candidates_require_named_employer_domain_and_country_before_prioritizing():
    row = {
        "title": "Marketing Intern",
        "company": "Example",
        "country": "in",
        "url": "https://jobs.example.com/jobs/marketing",
        "locations": ["Pune"],
    }
    ai = {**row, "title": "AI Automation Intern", "url": "https://example.com/jobs/ai"}
    data = {
        "country": "in",
        "jobs": [
            row,
            ai,
            ai,
            {**row, "country": "us"},
            {**ai, "url": "https://jobs.evil.com/example"},
            {**ai, "url": "https://example.keka.com/job/5"},
            {**ai, "company": "Keka", "url": "https://example.keka.com/job/5"},
        ],
    }
    results = posting_candidates(data, {"target_roles": ["AI Automation Engineer"]})
    assert [r["title"] for r in results] == ["AI Automation Intern", "Marketing Intern"]
    assert results[0]["source_url"] == SOURCE_URL
    assert results[0]["website"] == ""


@pytest.mark.asyncio
async def test_unavailable_source_reports_failure():
    reader = AsyncMock()
    reader.read.return_value = ("", "fetch failed")
    with pytest.raises(ValueError, match="unavailable"):
        await research_postings(reader, {})


@pytest.mark.asyncio
async def test_source_failure_independent_and_homepage_must_agree():
    import json

    from app.workers.research_postings import FRESHERFLOW

    row = {
        "title": "AI Intern",
        "company": "Example.AI",
        "status": "PUBLISHED",
        "applyLink": "https://careers.example.ai/jobs/intern",
        "companyWebsite": "https://example.ai",
        "locations": ["Chennai", "Remote"],
    }
    feed = {
        "jobs": [
            row,
            {**row, "companyWebsite": "https://unrelated.com"},
            {**row, "status": "EXPIRED"},
            {**row, "locations": ["Remote"]},
        ]
    }
    reader = AsyncMock()
    reader.read.side_effect = lambda url, _: (
        (json.dumps(feed), url) if url == FRESHERFLOW else ("", "offline")
    )
    found = await research_postings(reader, {})
    assert len(found) == 1 and found[0]["website"] == "https://example.ai"
    assert found[0]["source_url"] == FRESHERFLOW


def test_ai_goal_prioritizes_specialized_role_over_incidental_city_and_title_overlap():
    profile = {
        "locations": ["Pune"],
        "target_roles": ["AI Business Analyst", "AI Solutions Engineer"],
    }

    def lead(title, city, slug):
        return {
            "title": title,
            "company": "Sample",
            "locations": [city],
            "country": "in",
            "url": "https://sample.com/jobs/" + slug,
        }

    hints = posting_candidates(
        {
            "country": "in",
            "jobs": [
                lead("Business Analyst", "Pune", "analyst"),
                lead("AI System Engineer", "Bengaluru", "engineer"),
            ],
        },
        profile,
    )
    assert hints[0]["title"] == "AI System Engineer"
