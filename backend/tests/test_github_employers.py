import json
from unittest.mock import AsyncMock

import pytest

from app.workers import github_employers as gh


def org(**changes):
    return {
        "login": "pune-labs",
        "type": "Organization",
        "location": "Pune, India",
        "blog": "pune-labs.co.in",
        **changes,
    }


@pytest.mark.parametrize(
    "website",
    [
        "http://127.0.0.1/",
        "https://host.com@127.0.0.1",
        "https://www.linkedin.com/",
        "https://jobs.lever.co/a",
        "https://host.com/personal",
    ],
)
def test_excludes_non_employer_homepage(website):
    assert gh._lead(org(blog=website), "pune-labs") is None


@pytest.mark.asyncio
async def test_search_bound_provenance_and_dedup(monkeypatch):
    monkeypatch.setattr(gh, "time", lambda: 0)
    items = [{"login": f"firm-{n}", "type": "Organization"} for n in range(8)]
    docs = [
        {"items": items, "total_count": len(items)},
        *(org(login=i["login"]) for i in items[:4]),
    ]
    reader = AsyncMock()
    reader.read.side_effect = [(json.dumps(doc), "unused") for doc in docs]
    leads = await gh.github_leads(reader)
    assert reader.read.await_count == 5
    assert len(leads) == 1
    assert leads[0]["domain"] == "pune-labs.co.in"
    assert leads[0]["source_url"] == "https://github.com/firm-0"


@pytest.mark.asyncio
async def test_api_failure_is_visible():
    reader = AsyncMock()
    reader.read.return_value = ("", "HTTP 403")
    with pytest.raises(RuntimeError):
        await gh.github_leads(reader)


@pytest.mark.asyncio
async def test_page_window_with_partial_failure(monkeypatch):
    monkeypatch.setattr(gh, "time", lambda: 26 * 900)
    reader = AsyncMock()
    second_page = [{"login": f"org-{n}", "type": "Organization"} for n in range(8)]
    reader.read.side_effect = [
        (json.dumps({"total_count": 108, "items": []}), ""),
        (json.dumps({"total_count": 108, "items": second_page}), ""),
        (json.dumps(org(login="org-4")), ""),
        ("", "fetch failed (429)"),
    ]
    [lead] = await gh.github_leads(reader)
    assert lead["source_url"] == "https://github.com/org-4"
    assert reader.read.await_args_list[1].args[0].endswith("&page=2")
    assert reader.read.await_count == 4
