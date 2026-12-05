import pytest

from app.workers.rolling_discovery import verified_jobs

URL = "https://company.in/jobs/ai-engineer"
PAGE = """<main><h1>AI Engineer</h1><p>Location: Pune, India</p>
<h2>Responsibilities</h2><p>Build Python automation for customers and implement
retrieval workflows. Collaborate with the solutions team to test and document
customer integrations.</p><a href="/jobs/ai-engineer/apply">Apply now</a></main>"""


def test_plain_detail_extracts_employer_job_and_published_location():
    (job,) = verified_jobs(PAGE, URL, "company")
    assert (job["title"], job["location"], job["url"]) == (
        "AI Engineer",
        "Pune, India",
        URL,
    )


@pytest.mark.parametrize(
    "page,url",
    [
        (PAGE, "https://company.in/careers"),
        (PAGE.replace("Location: Pune, India", "Office: Pune, India"), URL),
        (PAGE.replace("/jobs/ai-engineer/apply", "https://example.com/apply"), URL),
        (PAGE.replace("/jobs/ai-engineer/apply", "/contact"), URL),
        (PAGE.replace("Apply now", "Applications are closed"), URL),
        (PAGE.replace("<a href", "<a hidden href"), URL),
        (
            PAGE
            + '<script type="application/ld+json">{"@type":"JobPosting","validThrough":"2001-01-01"}</script>',
            URL,
        ),
    ],
)
def test_plain_detail_rejects_missing_or_contradictory_evidence(page, url):
    assert not verified_jobs(page, url, "company")


@pytest.mark.asyncio
async def test_recruiting_landing_does_not_hide_jobs_index():
    from unittest.mock import AsyncMock

    from app.workers.rolling_discovery import inspect_lead

    root = "https://company.in/"
    lead = {"website": root, "domain": "company.in"}
    pages = {
        root: '<h1>Company</h1><a href="/careers">Careers</a>',
        root + "careers": '<h1>Careers</h1><a href="/jobs">Open positions</a>',
        root + "jobs": f'<h1>Jobs</h1><a href="{URL}">AI Engineer</a>',
        URL: PAGE,
    }
    reader = AsyncMock()
    reader.read.side_effect = lambda url, site: (pages[url], url)
    checked, jobs, _ = await inspect_lead(reader, lead)
    assert checked["careers_url"] == root + "jobs"
    assert [job["url"] for job in jobs] == [URL]


MAIL_URL = "https://acme.in/career/solutions-engineer"
MAIL_PAGE = f"""<html><head><meta property="og:title" content="Solutions Engineer | Acme Careers">
<meta property="og:url" content="{MAIL_URL}"></head><body><header><h1>Solutions Engineer</h1>
<div><p>Bengaluru</p><div>0-2 Years</div></div></header>
<h1>Role Overview</h1><p>Build and test employer integrations and AI-powered workflows for customers.
Help customers evaluate deployment tradeoffs during implementation.</p>
<h1>What We’re Looking For</h1><p>Experience using Python and FastAPI, and a demonstrated interest in engineering.</p>
<section><h1>Apply via mail</h1><p>Send your application and resume to hr@acme.in.</p>
<p>Include Solutions Engineer in the subject line.</p></section></body></html>"""


def test_role_specific_employer_mail_and_duplicate_section_headings():
    (job,) = verified_jobs(MAIL_PAGE, MAIL_URL, "company")
    assert job["title"] == "Solutions Engineer"
    assert job["location"] == "Bengaluru"
    assert job["url"] == MAIL_URL
    assert "0-2 years of experience" in job["jd_text"].lower()
    assert "@" not in job["jd_text"].lower()


@pytest.mark.parametrize(
    "page",
    [
        MAIL_PAGE.replace("hr@acme.in", "hr@external.org"),
        MAIL_PAGE.replace("Include Solutions Engineer", "Include Software Engineer"),
        MAIL_PAGE.replace("0-2 Years", "Engineering"),
        MAIL_PAGE.replace(
            'content="https://acme.in/career/solutions-engineer"',
            'content="https://acme.in/jobs"',
        ),
        MAIL_PAGE.replace("<section>", "<section hidden>"),
        MAIL_PAGE.replace("Build and test", "This job expired. Build and test"),
    ],
)
def test_invalid_email_role_evidence_is_not_verified(page):
    assert not verified_jobs(page, MAIL_URL, "company")
