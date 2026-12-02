"""Browser fallback: JS-shell fixture sites (synthetic). Allowlist, capacity, SSRF guards, and the
HTTP-vs-browser comparison: without the browser these sites yield zero jobs."""
import pytest

playwright = pytest.importorskip("playwright.async_api")

from scoutforge import fixtures
from scoutforge.browser import BrowserFetcher
from scoutforge.engine import Engine
from scoutforge.store import Store
from .conftest import local_cfg


def first_of_kind(k, lo=0, hi=400):
    for n in range(lo, hi):
        if fixtures.kind(n) == k:
            return n
    raise AssertionError(f"no fixture domain of kind {k}")


async def test_js_shell_needs_browser_and_browser_finds_jobs(fixture_web):
    port, _ = fixture_web
    n_js = first_of_kind("js")

    st1 = Store(":memory:")
    eng1 = Engine(st1, local_cfg(max_pages_per_domain=10))                    # no browser configured
    mid1 = st1.add_mission("t", {})
    eng1.seed(mid1, f"c{n_js}.test", "fixture", scheme="http", port=port)
    st1.commit()
    await eng1.run()
    assert st1.count("job_identity") == 0                                     # HTTP alone sees an empty shell

    st2 = Store(":memory:")
    br = BrowserFetcher(max_concurrent=1, max_renders=10, suffix_map={".test": "127.0.0.1"})
    br.allow(f"c{n_js}.test")
    eng2 = Engine(st2, local_cfg(max_pages_per_domain=10, browser=br))
    mid2 = st2.add_mission("t", {})
    eng2.seed(mid2, f"c{n_js}.test", "fixture", scheme="http", port=port)
    st2.commit()
    res = await eng2.run()
    assert res["js_shell_detected"] >= 1 and res["browser_fallbacks"] >= 1 and res.get("browser_fail", 0) == 0
    assert st2.count("job_identity") > 0                                      # the rendered shell revealed the careers path
    # jobs here come from the careers page fetched over HTTP after the render revealed the link;
    # jobs_browser_only counts jobs extracted from rendered pages themselves (0 in this fixture)
    assert res.get("jobs_browser_only", 0) == 0


async def test_browser_allowlist_denies_unlisted_domains(fixture_web):
    port, _ = fixture_web
    n_js = first_of_kind("js")
    br = BrowserFetcher(suffix_map={".test": "127.0.0.1"})                    # empty allowlist
    assert await br.render(f"http://c{n_js}.test:{port}/", allow_private=True) is None
    assert br.renders == 0                                                    # never even opened a page
    await br.aclose()


async def test_browser_capacity_budget(fixture_web):
    port, _ = fixture_web
    n_js = first_of_kind("js")
    br = BrowserFetcher(max_renders=1, suffix_map={".test": "127.0.0.1"})
    br.allow(f"c{n_js}.test")
    first = await br.render(f"http://c{n_js}.test:{port}/", allow_private=True)
    assert first is not None and "Company" in first
    assert await br.render(f"http://c{n_js}.test:{port}/", allow_private=True) is None   # budget spent
    await br.aclose()


async def test_browser_blocks_private_ips_outside_fixture_mode():
    br = BrowserFetcher()
    br.allow("localhost")
    assert await br.render("http://127.0.0.1:1/", allow_private=False) is None
    assert await br.render("http://169.254.169.254/latest/meta-data", allow_private=False) is None
    assert await br.render("file:///etc/passwd", allow_private=False) is None
    await br.aclose()
