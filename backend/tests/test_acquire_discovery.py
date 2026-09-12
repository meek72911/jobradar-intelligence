"""DISCOVERY + ADAPTIVE slice tests: robots, discover, scoring, canonical URLs,
adaptive selectors/configs, repair gates."""

from __future__ import annotations

from app.acquisition import adaptive, canonical_url, repair
from app.acquisition.adaptive import (
    bump_version,
    dom_text_blocks,
    propose_selectors,
    rollback,
    score_candidate,
    to_config,
    validate_config,
)
from app.acquisition.canonical_url import normalize, same_job_url
from app.acquisition.discovery import (
    discover_source,
    parse_robots,
    score_url,
    should_crawl,
)


class FakeResp:
    def __init__(self, text="", status_code=200):
        self.text = text
        self.status_code = status_code


class FakeClient:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    async def get(self, url, **kwargs):
        self.calls.append(url)
        if url not in self.routes:
            raise ConnectionError("down: " + url)
        text, status = self.routes[url]
        return FakeResp(text, status)


ROBOTS = """# Acme robots
User-agent: *
Disallow: /admin
Allow: /careers
Crawl-delay: 2
Sitemap: https://acme.com/sitemap.xml

User-agent: badbot
Disallow: /
"""

HOME = """<html><head>
<link rel="alternate" type="application/rss+xml" href="/jobs/rss.xml" />
<title>Acme</title></head><body>
<a href="/careers">Careers</a>
<a href="/careers/engineering">Engineering roles</a>
<a href="https://boards.greenhouse.io/acme/jobs/101">Backend Engineer</a>
<a href="/blog/launch">Blog post</a>
<a href="/jobs/202-product-designer">Designer</a>
</body></html>"""

CAREERS = '<html><body><a href="/careers/engineering">Eng</a></body></html>'
JOBS = '<html><body><a href="/jobs/202-product-designer">Designer</a></body></html>'
SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://acme.com/jobs/101-senior-backend-engineer</loc></url>
<url><loc>https://acme.com/jobs/202-product-designer</loc></url>
<url><loc>https://acme.com/blog/launch</loc></url>
</urlset>"""


def _routes():
    return {
        "https://acme.com/robots.txt": (ROBOTS, 200),
        "https://acme.com/": (HOME, 200),
        "https://acme.com/careers": (CAREERS, 200),
        "https://acme.com/jobs": (JOBS, 200),
        "https://acme.com/sitemap.xml": (SITEMAP, 200),
    }


ADAPTIVE_HTML = """<html><head><title>Acme Jobs</title>
<style>.job-title { color: red; }</style></head><body>
<nav><a href="/home">Nav link</a></nav>
<h1 class="job-title">Senior Backend Engineer</h1>
<span class="job-location">San Francisco, CA</span>
<p class="job-desc">We are hiring a Senior Backend Engineer to build and scale
our platform. Responsibilities include designing APIs and owning services end
to end. Requirements: 5+ years of experience with Python and strong skills in
distributed systems. Benefits include competitive salary, equity, and flexible
time off. You will work with a talented team. Apply today and join us in our
mission to build great products for customers everywhere around the world.</p>
<script>var analytics = 1;</script>
<footer>Privacy Policy footer text</footer>
</body></html>"""


# robots ---------------------------------------------------------------


def test_parse_robots_star_group():
    parsed = parse_robots(ROBOTS)
    assert parsed["disallows"] == ["/admin"]
    assert parsed["allows"] == ["/careers"]
    assert parsed["crawl_delay"] == 2.0
    assert parsed["sitemaps"] == ["https://acme.com/sitemap.xml"]


def test_parse_robots_ignores_other_agents_and_empty():
    parsed = parse_robots("User-agent: badbot\nDisallow: /\n")
    assert parsed["disallows"] == []
    assert parse_robots("") == {
        "disallows": [],
        "allows": [],
        "crawl_delay": None,
        "sitemaps": [],
    }
    assert parse_robots(None)["sitemaps"] == []


def test_parse_robots_case_insensitive_and_comments():
    txt = (
        "USER-AGENT: *\n# comment\ndisallow: /tmp # inline\nSITEMAP: https://x/s.xml\n"
    )
    parsed = parse_robots(txt)
    assert parsed["disallows"] == ["/tmp"]
    assert parsed["sitemaps"] == ["https://x/s.xml"]


# discover_source ------------------------------------------------------


async def test_discover_source_happy_path():
    client = FakeClient(_routes())
    out = await discover_source("acme.com", client=client)
    assert out["domain"] == "acme.com"
    assert "https://acme.com/careers" in out["careers_urls"]
    assert "https://boards.greenhouse.io/acme/jobs/101" in out["careers_urls"]
    assert out["ats"] == {"ats_type": "greenhouse", "board_hint": "acme"}
    assert out["sitemaps"] == ["https://acme.com/sitemap.xml"]
    assert out["rss"] == ["https://acme.com/jobs/rss.xml"]
    assert out["robots"]["disallows"] == ["/admin"]
    assert "https://acme.com/jobs/101-senior-backend-engineer" in out["job_hints"]
    assert "https://acme.com/blog/launch" not in out["job_hints"]
    assert out["errors"] == []
    assert len(client.calls) <= 5


async def test_discover_source_error_tolerance():
    routes = _routes()
    del routes["https://acme.com/jobs"]
    client = FakeClient(routes)
    out = await discover_source("https://acme.com/", client=client)
    assert "https://acme.com/careers" in out["careers_urls"]
    assert len(out["errors"]) == 1
    assert "https://acme.com/jobs" in out["errors"][0]


async def test_discover_source_never_raises():
    class Exploding:
        async def get(self, url, **kwargs):
            raise RuntimeError("boom")

    out = await discover_source("acme.com", client=Exploding())
    assert out["domain"] == "acme.com"
    assert out["careers_urls"] == []
    assert out["ats"] == {"ats_type": "unknown", "board_hint": None}
    assert len(out["errors"]) >= 1


# score_url / should_crawl ---------------------------------------------


def test_score_url_job_beats_blog():
    job = score_url("https://acme.com/jobs/101-senior-backend-engineer")
    blog = score_url("https://acme.com/blog/launch-post")
    assert 0.0 <= blog <= 1.0 and 0.0 <= job <= 1.0
    assert job > blog


def test_score_url_signals():
    ats = score_url("https://boards.greenhouse.io/acme/jobs/101")
    assert ats >= 0.8
    asset = score_url("https://acme.com/assets/logo.png")
    assert asset < 0.3
    boosted = score_url(
        "https://acme.com/jobs/101",
        history={"successes": ["https://acme.com/jobs/101"]},
    )
    plain = score_url("https://acme.com/jobs/101")
    assert boosted >= plain


def test_should_crawl_stop_conditions():
    job = "https://acme.com/jobs/101-senior-backend-engineer"
    blog = "https://acme.com/blog/launch-post"
    assert should_crawl(job, budget_state={}, seen={job}) == (False, "seen")
    assert should_crawl(job, budget_state={"paused": True}, seen=set()) == (
        False,
        "paused",
    )
    assert should_crawl(job, budget_state={"remaining": 0}, seen=set()) == (
        False,
        "budget_exhausted",
    )
    assert should_crawl(job, budget_state={"used": 10, "budget": 10}, seen=set()) == (
        False,
        "budget_exhausted",
    )
    assert should_crawl(blog, budget_state={"min_score": 0.5}, seen=set()) == (
        False,
        "low_score",
    )
    assert should_crawl(job, budget_state={}, seen=set()) == (True, "ok")


def test_should_crawl_seen_normalized():
    url = "https://acme.com/jobs/?utm_source=x"
    seen = {"https://acme.com/jobs/"}
    assert should_crawl(url, budget_state={}, seen=seen) == (False, "seen")


# canonical_url --------------------------------------------------------


def test_normalize_tracking_strip_and_sort():
    assert (
        normalize("HTTPS://ACME.COM:443/Jobs/?utm_source=x&b=2&a=1")
        == "https://acme.com/Jobs?a=1&b=2"
    )
    assert normalize("https://acme.com/x?ref=abc") == "https://acme.com/x"
    assert (
        normalize("https://acme.com/x?fbclid=1&gclid=2&source=y")
        == "https://acme.com/x"
    )


def test_normalize_keeps_job_ids():
    assert (
        normalize("https://acme.com/job?gh_jid=123&utm_medium=email")
        == "https://acme.com/job?gh_jid=123"
    )
    assert (
        normalize("https://acme.com/apply?jobId=abc-123&fbclid=z")
        == "https://acme.com/apply?jobId=abc-123"
    )


def test_normalize_trailing_slash_ports_case():
    assert normalize("https://acme.com/careers/") == "https://acme.com/careers"
    assert normalize("https://acme.com/") == "https://acme.com/"
    assert normalize("http://acme.com:80/careers") == "http://acme.com/careers"
    assert normalize("https://acme.com:8443/x") == "https://acme.com:8443/x"
    assert normalize("https://ACME.COM/X") == "https://acme.com/X"


def test_normalize_relative_base():
    assert (
        normalize("/jobs/1", base="https://acme.com/careers")
        == "https://acme.com/jobs/1"
    )


def test_same_job_url():
    assert same_job_url(
        "https://acme.com/jobs/1?utm_source=x", "https://acme.com/jobs/1"
    )
    assert not same_job_url(
        "https://acme.com/job?gh_jid=1", "https://acme.com/job?gh_jid=2"
    )
    assert canonical_url.same_job_url("https://acme.com/a/", "https://acme.com/a")


# adaptive -------------------------------------------------------------


def test_dom_text_blocks_skips_noise():
    blocks = dom_text_blocks(ADAPTIVE_HTML)
    texts = [b["text"] for b in blocks]
    assert any("Senior Backend Engineer" in t for t in texts)
    assert not any("Nav link" in t for t in texts)
    assert not any("Privacy Policy" in t for t in texts)
    assert not any("analytics" in t for t in texts)
    assert not any("color: red" in t for t in texts)
    first = blocks[0]
    assert {"tag", "attrs", "text", "depth", "path"} <= set(first)


def test_score_candidate_prefers_heading_for_title():
    blocks = dom_text_blocks(ADAPTIVE_HTML)
    title_block = next(b for b in blocks if b["text"] == "Senior Backend Engineer")
    desc_block = next(b for b in blocks if b["tag"] == "p")
    assert score_candidate(title_block, "title") > score_candidate(desc_block, "title")
    assert score_candidate(desc_block, "description") > score_candidate(
        title_block, "description"
    )


def test_propose_selectors_shape_and_order():
    blocks = dom_text_blocks(ADAPTIVE_HTML)
    proposals = propose_selectors(blocks, "title")
    assert proposals
    assert {"selector", "value", "confidence"} <= set(proposals[0])
    confs = [p["confidence"] for p in proposals]
    assert confs == sorted(confs, reverse=True)
    assert len({p["selector"] for p in proposals}) == len(proposals)
    assert "Senior Backend Engineer" in proposals[0]["value"]
    assert propose_selectors([], "title") == []


def test_validate_config_ok_and_missing():
    blocks = dom_text_blocks(ADAPTIVE_HTML)
    selectors = {
        field: propose_selectors(blocks, field)[:1]
        for field in ("title", "location", "description")
    }
    config = to_config(selectors, 1)
    good = validate_config(config, blocks, ["title", "location", "description"])
    assert good["ok"] and good["missing"] == []
    assert "Senior Backend Engineer" in good["extracted"]["title"]
    bad = validate_config(config, blocks, ["title", "salary"])
    assert not bad["ok"] and bad["missing"] == ["salary"]


def test_bump_version_and_rollback():
    blocks = dom_text_blocks(ADAPTIVE_HTML)
    old = to_config({"title": propose_selectors(blocks, "title")[:1]}, 1)
    new = bump_version(old, {"title": propose_selectors(blocks, "title")[:1]})
    assert new["version"] == 2
    assert len(new["history"]) == 1
    assert new["history"][-1]["version"] == 1
    assert new["history"][-1]["selectors"] == old["selectors"]
    restored = rollback(new)
    assert restored["version"] == 1
    assert restored["selectors"] == old["selectors"]
    assert adaptive.AdapterConfig.rollback(new)["version"] == 1


# repair ---------------------------------------------------------------


def test_diagnose_kinds():
    assert (
        repair.diagnose({"error": "upstream timeout after 10s"}, [], None, None)["kind"]
        == "TRANSIENT"
    )
    assert (
        repair.diagnose("401 Unauthorized: login required", [], None, None)["kind"]
        == "AUTH"
    )
    assert (
        repair.diagnose("403 Forbidden: blocked by captcha", [], None, None)["kind"]
        == "ACCESS"
    )
    assert (
        repair.diagnose("selector .job-title not found, empty result", [], None, None)[
            "kind"
        ]
        == "PARSER"
    )
    diag = repair.diagnose(
        "schema validation failed: missing required field: title",
        ["title", "location"],
        None,
        None,
    )
    assert diag["kind"] == "VALIDATION"
    assert diag["missing"] == ["title"]
    assert (
        repair.diagnose("something completely unexpected zebra", [], None, None)["kind"]
        == "UNKNOWN"
    )


def test_propose_fix_and_human_gate():
    blocks = dom_text_blocks(ADAPTIVE_HTML)
    diag = {"kind": "PARSER", "missing": ["title"]}
    fix = repair.propose_fix(diag, blocks, ["title"])
    assert fix["proposals"] and fix["proposals"][0]["field"] == "title"
    assert fix["needs_human"] is False
    auth_fix = repair.propose_fix(
        {"kind": "AUTH", "missing": ["title"]}, blocks, ["title"]
    )
    assert auth_fix["needs_human"] is True
    empty_fix = repair.propose_fix(diag, [], ["title"])
    assert empty_fix["needs_human"] is True


def test_accept_proposal_gates():
    ok = repair.accept_proposal({"confidence": 0.9, "version": 3}, [True, True])
    assert ok == {"activate": True, "version": 3}
    failed = repair.accept_proposal({"confidence": 0.95, "version": 3}, [True, False])
    assert failed == {"activate": False, "version": None}
    low = repair.accept_proposal({"confidence": 0.5, "version": 2}, [True])
    assert low["activate"] is False
    assert repair.accept_proposal({"confidence": 0.9}, [])["activate"] is False
