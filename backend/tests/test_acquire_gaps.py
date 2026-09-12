"""Gap-closure tests: canonical URLs, discovery paths, per-kind normalization."""

from app.acquisition.canonical_url import normalize, same_job_url
from app.acquisition.discovery import (
    discover_source,
    parse_robots,
    score_url,
    should_crawl,
)
from app.acquisition.normalize import normalize_job


def test_canonical_matrix():
    assert (
        normalize("HTTPS://Boards.Greenhouse.IO/acme/")
        == "https://boards.greenhouse.io/acme"
    )
    assert (
        normalize("https://x.co:443/jobs/?utm_source=a&fbclid=b") == "https://x.co/jobs"
    )
    assert "jobId=42" in normalize("https://x.co/j?b=2&jobId=42&a=1")
    assert normalize("https://x.co/j?b=2&a=1") == "https://x.co/j?a=1&b=2"
    assert normalize("/jobs/1", base="https://x.co/careers") == "https://x.co/jobs/1"
    assert (
        normalize("https://x.co/jobs/?gclid=abc&id= gh_1 ".replace(" ", ""))
        == "https://x.co/jobs?id=gh_1"
    )
    assert same_job_url("https://x.co/jobs/?utm_source=a", "https://x.co/jobs")
    assert not same_job_url("https://x.co/jobs/1", "https://x.co/jobs/2")


def test_robots_variants():
    r = parse_robots(
        "User-agent: *\nDisallow: /t/\nCrawl-delay: 5\nSitemap: https://x.co/s.xml"
    )
    assert r["crawl_delay"] == 5.0 and r["sitemaps"] == ["https://x.co/s.xml"]
    assert parse_robots(None)["disallows"] == []
    assert parse_robots("User-agent: bot\nDisallow: /")["disallows"] == []


def test_score_and_crawl_gates():
    assert score_url("https://x.co/careers/eng", title="Engineering jobs") > score_url(
        "https://x.co/blog велнес".replace(" велнес", "")
    )
    assert score_url("https://x.co/jobs/1?fbclid=a") < score_url("https://x.co/jobs/1")
    ok, why = should_crawl("https://x.co/jobs/1", budget_state={"ok": True}, seen=set())
    assert ok and why == "ok"
    ok, why = should_crawl(
        "https://x.co/jobs/1", budget_state={"ok": True}, seen={"https://x.co/jobs/1"}
    )
    assert not ok and why == "seen"
    ok, why = should_crawl("https://x.co/about", budget_state={"ok": False}, seen=set())
    assert not ok


class _Resp:
    def __init__(self, text="", final="https://acme.co/"):
        self._t = text
        self._u = final

    def raise_for_status(self):
        pass

    @property
    def text(self):
        return self._t

    @property
    def url(self):
        return self._u

    @property
    def headers(self):
        return {}

    @property
    def status_code(self):
        return 200


class _Client:
    def __init__(self, pages):
        self.pages = pages

    async def get(self, url, **kw):
        if url in self.pages:
            return self.pages[url]
        raise ConnectionError(f"no route {url}")


async def test_discover_source_happy_and_partial():
    home = (
        '<a href="/careers">Careers</a><a href="/blog">Blog</a>'
        '<a href="https://jobs.lever.co/acme">Jobs</a>'
        '<link rel="alternate" type="application/rss+xml" href="/jobs.xml">'
    )
    client = _Client(
        {
            "https://acme.co/robots.txt": _Resp(
                "User-agent: *\nSitemap: https://acme.co/sitemap.xml"
            ),
            "https://acme.co/": _Resp(home),
            "https://acme.co/careers": _Resp('<a href="/jobs/1">AI Eng</a>'),
            "https://acme.co/jobs": _Resp("no links"),
            "https://acme.co/sitemap.xml": _Resp("<urlset></urlset>"),
        }
    )
    out = await discover_source("acme.co", client=client)
    assert out["domain"] == "acme.co"
    assert any("lever.co" in u for u in out["job_hints"])
    assert out["sitemaps"] == ["https://acme.co/sitemap.xml"]
    assert out["rss"] == ["https://acme.co/jobs.xml"]


async def test_discover_source_survives_failures():
    out = await discover_source("https://gone.invalid/", client=_Client({}))
    assert out["domain"] == "gone.invalid"
    assert "errors" in out


def test_normalize_all_kinds():
    gh = normalize_job(
        {},
        origin={
            "kind": "greenhouse",
            "payload": {
                "id": 1,
                "title": "T",
                "location": {"name": "R"},
                "absolute_url": "https://u/1",
                "content": "<p>d</p>",
                "first_published": "2026-01-01",
            },
        },
    )["job"]
    assert gh["ats_type"] == "greenhouse" and gh["source_job_id"] == "1"
    lv = normalize_job(
        {},
        origin={
            "kind": "lever",
            "payload": {
                "id": "a",
                "text": "T",
                "categories": {"location": "R"},
                "hostedUrl": "https://u",
                "descriptionPlain": "d",
                "createdAt": 1756684800000,
            },
        },
    )["job"]
    assert (
        lv["source_job_id"] == "a" and lv["date_posted"] and "2025" in lv["date_posted"]
    )
    ab = normalize_job(
        {},
        origin={
            "kind": "ashby",
            "payload": {
                "id": "j",
                "title": "T",
                "locationName": "R",
                "jobUrl": "https://u",
                "descriptionPlain": "d",
                "publishedAt": "2026-01-01",
            },
        },
    )["job"]
    assert ab["ats_type"] == "ashby"
    wd = normalize_job(
        {},
        origin={
            "kind": "workday",
            "payload": {
                "title": "T",
                "externalPath": "/job/x_JR1",
                "locationsText": "Remote",
                "url": "https://acme.wd5.myworkdayjobs.com/en-US/External/job/x_JR1",
            },
        },
    )["job"]
    assert wd["application_url"].endswith("/job/x_JR1")
    jl = normalize_job(
        {},
        origin={
            "kind": "jsonld",
            "payload": {
                "title": "T",
                "description": "d",
                "hiringOrganization": {"name": "Acme"},
            },
        },
    )["job"]
    assert jl["company_name"] == "Acme"
    html = normalize_job(
        {"title": "T", "description": "d"}, origin={"kind": "html", "payload": {}}
    )["job"]
    assert html["title"] == "T" and html["ats_type"] == "unknown"
    unk = normalize_job({}, origin={"kind": "mystery", "payload": {}})["job"]
    assert unk["title"] == "" and unk["status"] == "raw"
