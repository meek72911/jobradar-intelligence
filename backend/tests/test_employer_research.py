import json
from unittest.mock import AsyncMock
from uuid import NAMESPACE_URL, uuid5

import pytest

from app.workers.employer_research import _same_organization, _verify_hint
from tests.support import MiniDB
from tests.test_rolling_discovery import ROLE, SITE, detail


def hint(website=SITE):
    return {
        "company_name": "Employer",
        "website": website,
        "url": ROLE,
        "title": "AI Engineer",
    }


def test_only_employer_linked_job_schema_corroborates_identity():
    def block(name, url):
        data = {
            "@type": "JobPosting",
            "title": "AI Engineer",
            "hiringOrganization": {"name": name, "sameAs": url},
        }
        return '<script type="application/ld+json">' + json.dumps(data) + "</script>"

    assert _same_organization(block("Employer", SITE), ROLE, "Employer")
    assert not _same_organization(block("Other", SITE), ROLE, "Employer")
    assert not _same_organization(
        block("Employer", "https://outside.org"), ROLE, "Employer"
    )


@pytest.mark.asyncio
async def test_repeat_job_transport_failure_then_confirmed_closure():
    company_id = str(uuid5(NAMESPACE_URL, "jobradar:direct-careers:example.com"))
    db = MiniDB(
        seed={
            "companies": [
                {
                    "id": company_id,
                    "source": "direct-careers",
                    "name": "Employer",
                    "careers_url": SITE,
                }
            ]
        }
    )
    reader = AsyncMock()
    reader.read.side_effect = [
        (detail(), ROLE),
        (detail(), ROLE),
        ("", "fetch failed"),
        ("<main><h1>AI Engineer</h1><p>Applications are closed</p></main>", ROLE),
    ]
    for _ in range(2):
        assert (await _verify_hint(reader, hint(), db))[0] == 1
    assert len(db.tables["postings"]) == 1
    assert (await _verify_hint(reader, hint(), db))[0] == 0
    assert db.tables["postings"][0]["verification"] == "VERIFIED"
    assert (await _verify_hint(reader, hint(""), db))[0] == 0
    assert db.tables["postings"][0]["verification"] == "EXPIRED"


@pytest.mark.asyncio
async def test_no_inferred_ownership_from_host_or_employer_name():
    reader = AsyncMock()
    reader.read.return_value = (detail(), ROLE)
    db = MiniDB()
    assert (await _verify_hint(reader, hint(""), db)) == (
        0,
        "Employer ownership unconfirmed",
    )
    assert (await _verify_hint(reader, hint("https://other.org"), db))[0] == 0
    assert reader.read.await_count == 1


def test_two_cycles_move_past_failed_and_successful_hints_then_recheck_oldest():
    from app.workers.employer_research import _select_hints

    hints = [{"url": f"https://acme.in/job/{i}"} for i in range(8)]
    first = _select_hints(hints, {}, [])
    history = {h["url"]: {"checked_at": "2026-01-01"} for h in first}
    second = _select_hints(hints, history, [])
    assert first == hints[:4]
    assert second == hints[4:]
    history.update({h["url"]: {"checked_at": "2026-01-02"} for h in second})
    assert _select_hints(hints, history, []) == first
    assert _select_hints([], history, [{"hint": hints[1]}]) == [hints[1]]


def test_expiry_applies_only_to_corresponding_employer_detail():
    from lxml import html

    from app.workers.employer_research import _expired_detail

    tree = html.fromstring(detail(expires="2001-01-01"))
    assert _expired_detail(tree, "AI Engineer", ROLE)
    assert not _expired_detail(tree, "Another job", ROLE)
    assert not _expired_detail(tree, "AI Engineer", ROLE + "-other")


@pytest.mark.asyncio
async def test_history_drives_two_actual_research_runs(monkeypatch):
    from app.workers import research_postings as source
    from app.workers.employer_research import check_research_postings
    from tests.support import MiniQuery

    def in_(query, key, values):
        query.rows = [r for r in query.rows if r[key] in values]
        return query

    def lte(query, key, value):
        query.rows = [r for r in query.rows if r[key] <= value]
        return query

    monkeypatch.setattr(MiniQuery, "in_", in_, raising=False)
    monkeypatch.setattr(MiniQuery, "lte", lte, raising=False)
    hints = [
        {**hint(), "url": ROLE + str(i), "source_url": "https://source.org/jobs"}
        for i in range(7)
    ]
    monkeypatch.setattr(source, "research_postings", AsyncMock(return_value=hints))
    db = MiniDB(seed={"job_research_checks": []})
    reader = AsyncMock()
    reader.read.return_value = ("", "fetch failed (503)")
    first = await check_research_postings(reader, {}, db)
    second = await check_research_postings(reader, {}, db)
    assert first["research_checked"] == second["research_checked"] == 4
    assert len(db.tables["job_research_checks"]) == 7
    assert all(
        row["outcome"] == "fetch failed (503)"
        for row in db.tables["job_research_checks"]
    )
    assert not db.tables["postings"]
