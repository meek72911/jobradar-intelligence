"""Browser network-isolation: the renderer must not touch anything outside the allowlisted
public domain - no private IPs, no metadata endpoints, no off-domain subresources, no
cross-render cookie carry-over."""

import os
import sys
from contextlib import suppress

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from aiohttp import web

from scoutforge.browser import BrowserFetcher

pytestmark = pytest.mark.asyncio


async def _serve(routes):
    app = web.Application()
    for path, handler in routes.items():
        app.router.add_get(path, handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, port


async def test_private_and_metadata_targets_refused():
    bf = BrowserFetcher(allow_regs={"example.com"})
    for u in (
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8080/x",
        "http://[::1]/x",
        "file:///etc/passwd",
        "http://192.168.1.1/router",
    ):
        assert await bf.render(u) is None, u
    await bf.aclose()


async def test_off_domain_subresources_aborted_and_cookies_isolated():
    hits = {"tracker": 0}

    async def page(req):
        return web.Response(
            text="<html><body><img src='http://tracker.test/pixel.gif'>"
            "<script>document.cookie='sess=abc'</script>hello shell</body></html>",
            content_type="text/html",
            headers={"Set-Cookie": "sid=xyz; Path=/"},
        )

    async def pixel(req):
        hits["tracker"] += 1
        return web.Response(body=b"GIF89a")

    runner, port = await _serve({"/page": page, "/pixel.gif": pixel})
    try:
        bf = BrowserFetcher(allow_regs={"site.test"}, max_renders=5)
        # map both names to the local server; tracker.test is OFF the allowlist
        bf._overrides["site.test"] = "127.0.0.1"
        bf._suffix_map[".test"] = "127.0.0.1"
        u = f"http://site.test:{port}/page"
        # allow_private False would veto 127.0.0.1; this test vets the ROUTING layer, so render via private allowed here
        html1 = await bf.render(u, allow_private=True)
        assert html1 and "hello shell" in html1
        assert hits["tracker"] == 0, "off-domain subresource was fetched"
        # second render: a fresh context must not carry the first render's cookie
        seen = {}

        async def echo(req):
            seen.update(req.cookies)
            return web.Response(text="ok")

        await runner.cleanup()
        runner2, port2 = await _serve({"/echo": echo})
        try:
            html2 = await bf.render(
                f"http://site.test:{port2}/echo", allow_private=True
            )
            assert html2 is not None
            assert seen.get("sid") is None and seen.get("sess") is None, (
                f"cookie leaked across renders: {seen}"
            )
        finally:
            await runner2.cleanup()
        await bf.aclose()
    finally:
        with suppress(Exception):
            await runner.cleanup()
