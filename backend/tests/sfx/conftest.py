import pytest
from aiohttp import web

from scoutforge.fixtures import make_app


@pytest.fixture
async def fixture_web(unused_tcp_port):
    state = {}
    app = make_app(200, state)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", unused_tcp_port)
    await site.start()
    yield unused_tcp_port, state
    await runner.cleanup()


def local_cfg(**kw):
    from scoutforge.engine import Config

    base = {
        "allow_private": True,
        "allow_any_port": True,
        "suffix_map": {".test": "127.0.0.1"},
        "per_host_delay": 0.0,
        "concurrency": 32,
    }
    base.update(kw)
    return Config(**base)
