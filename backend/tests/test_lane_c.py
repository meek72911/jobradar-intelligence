"""Lane C: HN parser + Workday board math."""

import app.workers.workday_discovery as wd
from app.lib.hn import parse_hn_comment
from app.workers.workday_discovery import (
    discover_board,
    fetch_board,
    normalize_stub,
    parse_board_url,
)


async def _no_throttle(*a):
    return None


def test_hn_parse_extracts_company_and_url():
    p = parse_hn_comment(
        "Runway | MTS Backend | REMOTE\nWe build video models. Apply https://jobs.ashbyhq.com/runway-ml/x"
    )
    assert (
        p
        and "Runway" in p["company_hint"]
        and p["url"].startswith("https://jobs.ashbyhq.com")
    )


def test_hn_parse_rejects_noise():
    assert parse_hn_comment("Cute cat photos") is None
    assert parse_hn_comment("short") is None
    assert parse_hn_comment("") is None


def test_parse_board_url():
    b = parse_board_url(
        "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite/job/x_JR1"
    )
    assert b == {
        "host": "nvidia.wd5.myworkdayjobs.com",
        "tenant": "nvidia",
        "site": "NVIDIAExternalCareerSite",
    }


def test_parse_board_url_rejects_non_workday():
    assert parse_board_url("https://boards.greenhouse.io/acme") is None


async def test_discover_board_reads_robots():
    class C:
        async def get(self, url, **k):
            class R:
                status_code = 200 if ".wd5." in url else 404
                text = "User-agent: *\nSitemap: https://acme.wd5.myworkdayjobs.com/External_Career_Site/sitemap.xml\n"

            return R()

    b = await discover_board(C(), "acme")
    assert b == {
        "host": "acme.wd5.myworkdayjobs.com",
        "tenant": "acme",
        "site": "External_Career_Site",
    }


async def test_fetch_board_pages_at_20(monkeypatch):
    monkeypatch.setattr(wd, "throttle", _no_throttle)
    calls = []

    class C:
        async def post(self, url, json, headers, timeout):
            calls.append(json)
            assert json["limit"] == 20  # the trap: never ask for more

            class R:
                def raise_for_status(self):
                    pass

                def json(self):
                    return {
                        "total": 1,
                        "jobPostings": [
                            {
                                "title": "AI Eng",
                                "externalPath": "/job/x_JR1",
                                "locationsText": "Remote",
                            }
                        ],
                    }

            return R()

    stubs, complete = await fetch_board(C(), {"host": "h", "tenant": "t", "site": "s"})
    assert complete is True and len(stubs) == 1 and calls[0]["offset"] == 0


async def test_fetch_board_empty_page_aborts_unsafe(monkeypatch):
    monkeypatch.setattr(wd, "throttle", _no_throttle)

    class C:
        async def post(self, *a, **k):
            class R:
                def raise_for_status(self):
                    pass

                def json(self):
                    return {"total": 500, "jobPostings": []}

            return R()

    stubs, complete = await fetch_board(C(), {"host": "h", "tenant": "t", "site": "s"})
    assert complete is False and stubs == []


def test_normalize_stub_skips_unactionable():
    assert (
        normalize_stub("c", {"host": "h", "site": "s"}, {"bulletFields": ["RQ1"]})
        is None
    )
    row = normalize_stub(
        "c",
        {"host": "h", "site": "s"},
        {"title": "T", "externalPath": "/job/x_JR9", "locationsText": "Remote"},
    )
    assert row["ats_job_id"] == "x_JR9" and row["url"].startswith("https://h/en-US/s")
