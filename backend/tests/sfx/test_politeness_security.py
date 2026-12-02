import asyncio
import socket
import time

import pytest

from scoutforge.engine import Engine
from scoutforge.fetcher import Fetcher, HostGate
from scoutforge.fixtures import kind
from scoutforge.store import Store

from .conftest import local_cfg


async def test_host_gate_enforces_spacing_and_single_inflight(fixture_web):
    port, _state = fixture_web
    gate = HostGate(delay=0.25, per_host=1)
    async with Fetcher(
        allow_private=True,
        allow_any_port=True,
        suffix_map={".test": "127.0.0.1"},
        gate=gate,
        per_host=4,
    ) as f:
        t0 = time.monotonic()
        rs = await asyncio.gather(
            *(f.fetch(f"http://c1.test:{port}/p/{i}") for i in range(6))
        )
        el = time.monotonic() - t0
    assert all(r.status == 200 for r in rs)
    h = f"c1.test:{port}"
    assert (
        gate.max_inflight_seen[h] == 1
    )  # concurrency 1 even though 6 were requested at once
    assert gate.min_gap_seen[h] >= 0.24 and el >= 5 * 0.24  # real spacing, measured


async def test_crawl_delay_honoured_and_not_capped(fixture_web):
    port, state = fixture_web
    state["robots_text"] = (
        "User-agent: *\nCrawl-delay: 45\n"  # larger than the old 30 s cap
    )
    st = Store(":memory:")
    eng = Engine(st, local_cfg(skip_crawl_delay_over=40))
    mid = st.add_mission("t", {})
    eng.seed(mid, "c3.test", "x", scheme="http", port=port)
    await eng.run()
    assert (
        eng.m["skipped_crawl_delay"] == 1 and eng.m["urls_attempted"] == 0
    )  # skipped, not hammered at 30 s
    assert [p for h, p in state["paths"] if p != "/robots.txt"] == []
    state["robots_text"] = "User-agent: *\nCrawl-delay: 1\n"
    state["paths"].clear()
    st2 = Store(":memory:")
    eng2 = Engine(st2, local_cfg(max_pages_per_domain=3))
    mid = st2.add_mission("t", {})
    eng2.seed(mid, "c3.test", "x", scheme="http", port=port)
    await eng2.run()
    assert (
        eng2.gate.host_delay[f"c3.test:{port}"] == 1.0
        and eng2.gate.min_gap_seen[f"c3.test:{port}"] >= 0.95
    )


async def test_redirect_destination_checked_against_its_own_robots(fixture_web):
    port, state = fixture_web
    blocked = next(i for i in range(200) if kind(i) == "norobots_careers")
    seen = []

    async def robots_ok(u):
        seen.append(u)
        return f"c{blocked}.test" not in u  # destination robots says no

    async with Fetcher(
        allow_private=True, allow_any_port=True, suffix_map={".test": "127.0.0.1"}
    ) as f:
        r = await f.fetch(f"http://c1.test:{port}/hop/{blocked}", robots_ok=robots_ok)
    assert r.error == "robots-disallowed-redirect" and seen
    assert (f"c{blocked}.test:{port}", "/careers") not in state[
        "paths"
    ]  # destination never requested


@pytest.mark.parametrize(
    "url",
    [
        "http://0x7f000001/",
        "http://0177.0.0.1/",
        "http://127.1/",
        "http://[::ffff:127.0.0.1]/",
        "http://0.0.0.0/",
        "http://[::]/",
        "http://2130706433/",
        "http://localhost./",
        "http://foo.localhost/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[fd00::1]/",
        "http://100.64.0.1/",
        "http://192.168.1.1/",
        "http://172.16.0.1/",
        "http://",
        "http://[::1",
        "http://a b.com/",
        "http://exa%00mple.com/",
        "http:///etc/passwd",
        "gopher://x.com/",
        "http://x.com:0/",
        "http://x.com:22/",
    ],
)
async def test_private_and_malformed_urls_never_connect(url):
    async with Fetcher(timeout=3) as f:
        r = await f.fetch(url)
    assert r.status == 0 and r.error, (url, r.error)


async def test_dns_rebinding_and_mixed_answers_blocked(monkeypatch):
    real = asyncio.get_running_loop().getaddrinfo
    answers = {
        "rebind.example": ["127.0.0.1"],
        "mixed.example": ["93.184.216.34", "10.0.0.7"],
        "meta.example": ["169.254.169.254"],
    }

    async def fake(host, port, **kw):
        if host in answers:
            return [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))
                for ip in answers[host]
            ]
        return await real(host, port, **kw)

    loop = asyncio.get_running_loop()
    monkeypatch.setattr(loop, "getaddrinfo", fake)
    async with Fetcher(timeout=3) as f:
        for h in answers:
            r = await f.fetch(f"http://{h}/")
            assert r.error.startswith("blocked"), (h, r.error)


async def test_redirect_to_private_ip_blocked_per_hop():
    async with Fetcher(timeout=3) as f:
        r = await f.fetch("http://127.0.0.1:1/")
    assert r.error.startswith("blocked")
