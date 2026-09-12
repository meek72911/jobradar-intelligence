"""Acquisition slice tests: providers, router, budgets, throttle.

Httpx-free: tiny FakeClient/FakeResp doubles only, no network.
"""

from __future__ import annotations

import asyncio

import pytest

from app.acquisition.budgets import BudgetExceeded, CrawlBudget, DomainThrottle
from app.acquisition.providers import (
    REQUIRED_KEYS,
    ATSProvider,
    BrowserProvider,
    ExternalProvider,
    HttpProvider,
    SitemapProvider,
    StructuredDataProvider,
)
from app.acquisition.router import COST_TABLE, METHOD_ORDER, estimate_cost, route


class FakeHttpError(Exception):
    pass


class FakeResp:
    def __init__(
        self,
        text="",
        json_data=None,
        status_code=200,
        headers=None,
        url="http://example.com/",
    ):
        self.text = text
        self._json = json_data
        self.status_code = status_code
        self.headers = headers or {"content-type": "text/html"}
        self.url = url
        self.content = (text or "").encode("utf-8")

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise FakeHttpError(f"HTTP {self.status_code}")


class FakeClient:
    """Minimal httpx double with get/post. Records calls for header asserts."""

    def __init__(self, get_resp=None, post_resp=None, get_exc=None, post_exc=None):
        self.get_resp = get_resp
        self.post_resp = post_resp
        self.get_exc = get_exc
        self.post_exc = post_exc
        self.get_calls = []
        self.post_calls = []

    async def get(self, url, **kw):
        self.get_calls.append({"url": url, **kw})
        if self.get_exc:
            raise self.get_exc
        if callable(self.get_resp):
            return self.get_resp(url, kw)
        return self.get_resp

    async def post(self, url, **kw):
        self.post_calls.append({"url": url, **kw})
        if self.post_exc:
            raise self.post_exc
        if callable(self.post_resp):
            return self.post_resp(url, kw)
        return self.post_resp


SITEMAP_XML = """<?xml version="1.0"?>
<urlset>
  <url><loc>https://acme.com/jobs/123</loc></url>
  <url><loc>https://acme.com/position/senior-eng</loc></url>
  <url><loc>https://acme.com/careers/eng/backend-1</loc></url>
  <url><loc>https://acme.com/about</loc></url>
  <url><loc>https://acme.com/jobs/456?ref=board</loc></url>
  <url><loc>https://acme.com/opening/789</loc></url>
</urlset>"""

LD_HTML = """<html><head>
<script type="application/ld+json">
{"@type": "JobPosting", "title": "Backend Eng",
 "hiringOrganization": {"name": "Acme"},
 "datePosted": "2026-01-01",
 "baseSalary": {"value": {"minValue": 100, "maxValue": 150}},
 "description": "<p>Build things</p>"}
</script>
</head><body>hi</body></html>"""


def _ok_resp():
    return FakeResp(text="<html>ok</html>", url="http://example.com/final")


def _all_providers():
    return [
        HttpProvider(),
        SitemapProvider(),
        StructuredDataProvider(),
        ATSProvider(),
        BrowserProvider(),
        ExternalProvider({"enabled": False, "endpoint": None}),
    ]


def _assert_keys(res):
    assert set(res.keys()) == set(REQUIRED_KEYS)
    assert res["status"] in ("ok", "failed")
    assert isinstance(res["content"], str)
    assert isinstance(res["structured_data"], list)
    assert isinstance(res["discovered_urls"], list)
    assert isinstance(res["metadata"], dict)
    assert isinstance(res["evidence"], dict)
    assert isinstance(res["diagnostics"], dict)
    for k in ("latency_ms", "requests", "bytes"):
        assert k in res["diagnostics"]


# ---- interface conformance ----


async def test_http_ok_keys():
    c = FakeClient(get_resp=_ok_resp())
    res = await HttpProvider().fetch("http://example.com/", client=c)
    _assert_keys(res)
    assert res["status"] == "ok"
    assert res["provider"] == "http"
    assert res["final_url"] == "http://example.com/final"


async def test_sitemap_ok_keys():
    c = FakeClient(get_resp=FakeResp(text=SITEMAP_XML, url="http://x/sitemap.xml"))
    res = await SitemapProvider().fetch("http://x/sitemap.xml", client=c)
    _assert_keys(res)
    assert res["status"] == "ok"
    assert res["content"] == ""
    assert len(res["discovered_urls"]) == 4


async def test_structured_ok_keys():
    c = FakeClient(get_resp=FakeResp(text=LD_HTML, url="http://x/job"))
    res = await StructuredDataProvider().fetch("http://x/job", client=c)
    _assert_keys(res)
    assert res["status"] == "ok"
    assert len(res["structured_data"]) == 1


async def test_ats_ok_keys():
    payload = {"jobs": [{"id": 1, "title": "T", "absolute_url": "http://j/1"}]}
    c = FakeClient(get_resp=FakeResp(text="{}", json_data=payload))
    res = await ATSProvider().fetch(
        "gh-board", client=c, ats_type="greenhouse", board="acme"
    )
    _assert_keys(res)
    assert res["status"] == "ok"


async def test_browser_stub_keys():
    res = await BrowserProvider().fetch("http://example.com/", client=FakeClient())
    _assert_keys(res)
    assert res["status"] == "failed"
    assert res["diagnostics"]["reason"] == "browser-escalation-point"
    assert res["diagnostics"]["needs"] == "playwright session"


async def test_external_disabled_keys():
    c = FakeClient(get_resp=_ok_resp())
    res = await ExternalProvider({"enabled": False, "endpoint": None}).fetch(
        "http://example.com/", client=c
    )
    _assert_keys(res)
    assert res["status"] == "failed"
    assert res["diagnostics"]["reason"] == "external-disabled"
    assert c.get_calls == [] and c.post_calls == []


async def test_no_raises_on_http_failure():
    err = FakeHttpError("boom")
    for p in _all_providers():
        c = FakeClient(get_exc=err, post_exc=err)
        if isinstance(p, ATSProvider):
            res = await p.fetch("tok", client=c, ats_type="greenhouse", board="b")
        else:
            res = await p.fetch("http://example.com/", client=c)
        _assert_keys(res)
        # browser/external-disabled never touch network: still well-formed failed
        assert res["status"] == "failed"


async def test_failure_dicts_well_formed():
    c = FakeClient(get_resp=FakeResp(text="x", status_code=500))
    for p in (HttpProvider(), SitemapProvider(), StructuredDataProvider()):
        res = await p.fetch("http://example.com/", client=c)
        _assert_keys(res)
        assert res["status"] == "failed"
        assert "error" in res["diagnostics"]


async def test_http_sends_ua_and_language():
    c = FakeClient(get_resp=_ok_resp())
    await HttpProvider().fetch("http://example.com/", client=c)
    headers = c.get_calls[0].get("headers", {})
    assert headers.get("Accept-Language") == "en-US"
    assert "job-agent" in headers.get("User-Agent", "")


async def test_http_default_timeout_25():
    c = FakeClient(get_resp=_ok_resp())
    await HttpProvider().fetch("http://example.com/", client=c)
    assert c.get_calls[0].get("timeout") == 25


# ---- sitemap / structured parsers ----


async def test_sitemap_drops_query_and_non_job():
    c = FakeClient(get_resp=FakeResp(text=SITEMAP_XML))
    res = await SitemapProvider().fetch("http://x/sitemap.xml", client=c)
    urls = res["discovered_urls"]
    assert all("?" not in u for u in urls)
    assert all(
        ("/job" in u or "position" in u or "opening" in u or "/careers/" in u)
        for u in urls
    )
    assert "https://acme.com/about" not in urls
    assert "https://acme.com/jobs/456?ref=board" not in urls


async def test_structured_fields():
    c = FakeClient(get_resp=FakeResp(text=LD_HTML))
    res = await StructuredDataProvider().fetch("http://x/", client=c)
    blk = res["structured_data"][0]
    assert blk["title"] == "Backend Eng"
    assert blk["employer"] == "Acme"
    assert blk["datePosted"] == "2026-01-01"
    assert blk["salary"] == {"minValue": 100, "maxValue": 150}
    assert "Build things" in blk["description"]


# ---- ATS mapping spot-checks ----


async def test_ats_greenhouse_mapping():
    payload = {
        "jobs": [
            {"id": 11, "title": "AI Eng", "absolute_url": "https://gh/j/11"},
        ]
    }
    c = FakeClient(get_resp=FakeResp(text="{}", json_data=payload))
    res = await ATSProvider().fetch("x", client=c, ats_type="greenhouse", board="acme")
    assert res["status"] == "ok"
    assert res["structured_data"][0]["title"] == "AI Eng"
    assert res["structured_data"][0]["url"] == "https://gh/j/11"
    assert res["structured_data"][0]["raw"]["id"] == 11
    assert "boards-api.greenhouse.io" in c.get_calls[0]["url"]
    assert "content=true" in c.get_calls[0]["url"]


async def test_ats_lever_mapping_list():
    payload = [{"id": "a1", "text": "Designer", "hostedUrl": "https://lev/a1"}]
    c = FakeClient(get_resp=FakeResp(text="{}", json_data=payload))
    res = await ATSProvider().fetch("x", client=c, ats_type="lever", board="acme")
    assert res["structured_data"][0] == {
        "title": "Designer",
        "url": "https://lev/a1",
        "raw": payload[0],
    }
    assert "api.lever.co" in c.get_calls[0]["url"]
    assert "mode=json" in c.get_calls[0]["url"]


async def test_ats_lever_mapping_dict():
    payload = {"data": [{"id": "b2", "text": "PM", "hostedUrl": "https://lev/b2"}]}
    c = FakeClient(get_resp=FakeResp(text="{}", json_data=payload))
    res = await ATSProvider().fetch("x", client=c, ats_type="lever", board="acme")
    assert res["structured_data"][0]["title"] == "PM"


async def test_ats_ashby_mapping():
    payload = {
        "jobs": [{"id": "z1", "title": "Eng", "jobUrl": "https://ashby/z1"}],
    }
    c = FakeClient(get_resp=FakeResp(text="{}", json_data=payload))
    res = await ATSProvider().fetch("x", client=c, ats_type="ashby", board="acme")
    assert res["structured_data"][0]["url"] == "https://ashby/z1"
    assert "api.ashbyhq.com" in c.get_calls[0]["url"]


async def test_ats_workday_mapping_tuple_board():
    payload = {
        "total": 1,
        "jobPostings": [{"title": "WD Eng", "externalPath": "/job/WD_123"}],
    }
    c = FakeClient(post_resp=FakeResp(text="{}", json_data=payload))
    board = ("acme.wd5.myworkdayjobs.com", "acme", "External")
    res = await ATSProvider().fetch("x", client=c, ats_type="workday", board=board)
    assert res["status"] == "ok"
    entry = res["structured_data"][0]
    assert entry["title"] == "WD Eng"
    assert (
        entry["url"] == "https://acme.wd5.myworkdayjobs.com/en-US/External/job/WD_123"
    )
    posted = c.post_calls[0]
    assert "/wday/cxs/acme/External/jobs" in posted["url"]
    assert posted.get("json") == {"limit": 20, "offset": 0}


async def test_ats_unknown_fails_no_raise():
    c = FakeClient(get_resp=FakeResp(text="{}", json_data={}))
    res = await ATSProvider().fetch("x", client=c, ats_type="unknown", board="b")
    _assert_keys(res)
    assert res["status"] == "failed"
    assert "error" in res["diagnostics"]


async def test_ats_missing_board_fails():
    c = FakeClient(get_resp=FakeResp(text="{}", json_data={}))
    res = await ATSProvider().fetch(
        "http://example.com/", client=c, ats_type="greenhouse"
    )
    assert res["status"] == "failed"


async def test_external_enabled_hits_endpoint():
    c = FakeClient(get_resp=FakeResp(text="ext-ok"))
    p = ExternalProvider({"enabled": True, "endpoint": "https://ext.example/feed"})
    res = await p.fetch("http://example.com/", client=c)
    assert res["status"] == "ok"
    assert c.get_calls[0]["url"] == "https://ext.example/feed"


# ---- router matrix ----


def test_router_base_order():
    assert METHOD_ORDER == [
        "ats",
        "http",
        "sitemap",
        "structured",
        "browser",
        "external",
        "human",
    ]


def test_router_ats_known_first():
    src = {"ats_type": "greenhouse", "ats_board_token": "acme"}
    order = route(src, {})
    assert order[0] == "ats"


def test_router_ats_unknown_removed():
    order = route({"ats_type": "unknown"}, {})
    assert "ats" not in order
    order2 = route({"ats_type": "greenhouse"}, {})
    assert "ats" not in order2


def test_router_js_required():
    src = {"ats_type": "greenhouse", "ats_board_token": "acme"}
    order = route(src, {"javascript_required": True})
    assert order.index("browser") < order.index("http")
    assert order.index("browser") > order.index("ats")
    assert order.index("browser") > order.index("structured")


def test_router_paused_only_human():
    assert route({"source_health": "PAUSED"}, {}) == ["human"]
    assert route({}, {"source_health": "PAUSED"}) == ["human"]


def test_router_failure_history_demotes_browser():
    src = {"ats_type": "greenhouse", "ats_board_token": "acme"}
    plain = route(src, {})
    assert plain.index("browser") > plain.index("structured")
    demoted = route(
        {"consecutive_failures": 3, "ats_type": "x", "ats_board_token": "b"}, {}
    )
    assert demoted.index("browser") > demoted.index("structured")
    # demotion wins over js boost: browser sits just before external
    both = route(src, {"javascript_required": True, "consecutive_failures": 2})
    assert both.index("browser") > both.index("structured")
    assert both.index("browser") == both.index("external") - 1


def test_router_urgent_cheap_http_first():
    order = route({}, {"freshness": "urgent", "cheap_history": True})
    assert order[0] == "http"
    src = {"ats_type": "lever", "ats_board_token": "acme"}
    order2 = route(src, {"freshness": "urgent", "cheap_history": True})
    assert order2[0] == "ats"
    assert order2[1] == "http"


def test_router_deterministic_pure():
    src = {"ats_type": "greenhouse", "ats_board_token": "acme"}
    sig = {"javascript_required": True}
    before = list(METHOD_ORDER)
    assert route(src, sig) == route(dict(src), dict(sig))
    assert METHOD_ORDER == before


def test_estimate_cost():
    est = estimate_cost(["ats", "http", "structured", "browser", "external", "human"])
    assert est["breakdown"] == {
        "ats": 1,
        "http": 1,
        "structured": 2,
        "browser": 50,
        "external": 200,
        "human": 0,
    }
    assert est["total"] == 254


def test_estimate_cost_table_matches():
    assert COST_TABLE == {
        "ats": 1,
        "http": 1,
        "sitemap": 1,
        "structured": 2,
        "browser": 50,
        "external": 200,
        "human": 0,
    }
    assert estimate_cost([]) == {"total": 0, "breakdown": {}}


# ---- budgets ----


def test_budget_trips_max_pages():
    b = CrawlBudget(
        max_pages=2,
        max_browser_pages=10,
        max_llm_calls=10,
        max_seconds=60,
        max_cost=100,
        max_concurrency=2,
    )
    b.consume(pages=2)
    with pytest.raises(BudgetExceeded) as ei:
        b.consume(pages=1)
    assert ei.value.limit == "max_pages"


def test_budget_trips_browser():
    b = CrawlBudget(
        max_pages=100,
        max_browser_pages=1,
        max_llm_calls=10,
        max_seconds=60,
        max_cost=100,
        max_concurrency=2,
    )
    with pytest.raises(BudgetExceeded) as ei:
        b.consume(browser=2)
    assert ei.value.limit == "max_browser_pages"


def test_budget_trips_llm():
    b = CrawlBudget(
        max_pages=100,
        max_browser_pages=10,
        max_llm_calls=1,
        max_seconds=60,
        max_cost=100,
        max_concurrency=2,
    )
    with pytest.raises(BudgetExceeded) as ei:
        b.consume(llm=2)
    assert ei.value.limit == "max_llm_calls"


def test_budget_trips_cost():
    b = CrawlBudget(
        max_pages=100,
        max_browser_pages=10,
        max_llm_calls=10,
        max_seconds=60,
        max_cost=5,
        max_concurrency=2,
    )
    with pytest.raises(BudgetExceeded) as ei:
        b.consume(cost=6)
    assert ei.value.limit == "max_cost"


def test_budget_elapsed_and_summary():
    b = CrawlBudget(
        max_pages=10,
        max_browser_pages=10,
        max_llm_calls=10,
        max_seconds=60,
        max_cost=10,
        max_concurrency=2,
    )
    assert b.elapsed_ok(100.0, 150.0) is True
    assert b.elapsed_ok(100.0, 200.0) is False
    b.consume(pages=3, cost=2)
    s = b.summary()
    assert s["used_pages"] == 3
    assert s["remaining_pages"] == 7
    assert s["used_cost"] == 2


# ---- throttle ----


async def test_throttle_backoff_growth():
    t = DomainThrottle(min_interval=1.0, jitter=0.0)
    assert t.interval_for("d.com") == 1.0
    assert t.note_error("d.com") == 2.0
    assert t.note_error("d.com") == 4.0
    for _ in range(10):
        t.note_error("d.com")
    assert t.interval_for("d.com") == 60.0


async def test_throttle_acquire_release_no_deadlock():
    t = DomainThrottle(min_interval=0.0, max_concurrency=1, jitter=0.0)
    await t.acquire("d.com")
    t.release("d.com")
    await t.acquire("d.com")
    t.release("d.com")
    # concurrent acquires serialize without deadlock
    await asyncio.gather(t.acquire("d2.com"), t.acquire("d3.com"))
    t.release("d2.com")
    t.release("d3.com")
