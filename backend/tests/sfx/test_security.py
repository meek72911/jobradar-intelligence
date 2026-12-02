import pytest

from scoutforge.fetcher import Fetcher


@pytest.mark.parametrize(
    "url,expect",
    [
        ("http://127.0.0.1/", "blocked"),
        ("http://169.254.169.254/latest/meta-data", "blocked"),
        ("http://localhost/", "blocked"),
        ("http://10.0.0.5/", "blocked"),
        ("http://[::1]/", "blocked"),
        ("http://0.0.0.0/", "blocked"),
        ("http://example.com:8080/", "blocked:bad-port"),
        ("http://user:pw@example.com/", "blocked:userinfo"),
        ("file:///etc/passwd", "blocked:bad-scheme"),
        ("http://2130706433/", "blocked"),  # decimal-encoded 127.0.0.1
    ],
)
async def test_ssrf_blocked_without_network(url, expect):
    async with Fetcher(timeout=3) as f:
        r = await f.fetch(url)
    assert r.error.startswith(expect) and r.status == 0


async def test_redirect_to_private_is_blocked(fixture_web):
    # public-mode fetcher can never reach loopback even if a (fixture) server redirects there
    port, _ = fixture_web
    async with Fetcher(timeout=3) as f:
        r = await f.fetch(f"http://127.0.0.1:{port}/redir")
    assert r.error.startswith("blocked")
