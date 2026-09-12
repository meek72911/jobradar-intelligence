"""Lane D tests: cached-act, replay recorder, and a REAL browser E2E against a local fixture.
E2E skips gracefully when no Chromium is installed (CI without browsers)."""

import os
import shutil

import pytest

from app.adapters.cached import ActionCache, act_cached
from app.adapters.replay import ReplayRecorder
from tests.test_adapters import FakePage


async def test_cache_hit_skips_list():
    cache = ActionCache({"email": "#email"})
    page = FakePage(["#email", "input[name='email']"])
    attempts: list = []
    assert (
        await act_cached(
            page,
            cache,
            "email",
            ["#nope", "input[name='email']"],
            "fill",
            "v",
            attempts,
        )
        is True
    )
    assert page.filled == {"#email": "v"}


async def test_cache_learns_new_winner():
    cache = ActionCache()
    page = FakePage(["input[name='email']"])
    await act_cached(
        page, cache, "email", ["#email", "input[name='email']"], "fill", "v", []
    )
    assert cache.get("email") == "input[name='email']"


async def test_cache_miss_all_false():
    assert (
        await act_cached(FakePage([]), ActionCache(), "x", ["#a"], "click", "", [])
        is False
    )


def test_recorder_collects_posts():
    rec = ReplayRecorder()

    class Req:
        method = "POST"
        url = "https://boards-api.greenhouse.io/v1/boards/a/jobs/1"

    class Pg:
        def on(self, ev, cb):
            cb(Req())

    rec.attach(Pg())
    plan = rec.plan()
    assert plan == {
        "requests_seen": 1,
        "posts": [
            {
                "method": "POST",
                "url": "https://boards-api.greenhouse.io/v1/boards/a/jobs/1",
            }
        ],
        "replayable": True,
    }


CHROME = (
    shutil.which("chromium") is not None
    or os.path.exists(os.path.expanduser("~/Library/Caches/ms-playwright"))
    or bool(os.environ.get("PLAYWRIGHT_BROWSERS_PATH"))
)

needs_browser = pytest.mark.skipif(not CHROME, reason="no Chromium installed")


@needs_browser
async def test_e2e_greenhouse_fixture(tmp_path):
    """Real Chromium, local fixture, no network. Proves the adapter flow end-to-end."""
    from playwright.async_api import async_playwright

    from app.adapters import greenhouse

    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture")
    fixture = os.path.join(
        os.path.dirname(__file__), "fixtures", "greenhouse_form.html"
    )
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        try:
            page = await (await browser.new_context()).new_page()
            ok = await greenhouse.submit_flow(
                page,
                [],
                job_url=f"file://{fixture}",
                answers={"name": "Meek M", "email": "m@x.co", "phone": "1555"},
                resume_path=str(resume),
            )
            assert ok is True
        finally:
            await browser.close()


async def _e2e_adapter(tmp_path, module, fixture_name):
    from playwright.async_api import async_playwright

    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fixture")
    fixture = os.path.join(os.path.dirname(__file__), "fixtures", fixture_name)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        try:
            page = await (await browser.new_context()).new_page()
            return await module.submit_flow(
                page,
                [],
                job_url=f"file://{fixture}",
                answers={"name": "Meek M", "email": "m@x.co", "phone": "1555"},
                resume_path=str(resume),
            )
        finally:
            await browser.close()


@needs_browser
async def test_e2e_lever_fixture(tmp_path):
    from app.adapters import lever

    assert await _e2e_adapter(tmp_path, lever, "lever_form.html") is True


@needs_browser
async def test_e2e_ashby_fixture(tmp_path):
    from app.adapters import ashby

    assert await _e2e_adapter(tmp_path, ashby, "ashby_form.html") is True


@needs_browser
async def test_e2e_workday_fixture(tmp_path):
    from app.adapters import workday

    assert await _e2e_adapter(tmp_path, workday, "workday_form.html") is True
