"""Isolated Playwright browser fallback for JS-shell pages. Used ONLY when the plain HTTP fetch
yielded a JS shell (no text, app root div): allowlisted registrable domains, capacity-limited,
SSRF-guarded per request, one fresh context per render. Metrics go through the engine's counters.
The browser does its own DNS, so per-request host vetting is the guard (rebinding window noted in
SECURITY_REVIEW); it never sees credentials, cookies, or anything but public pages.
"""
from __future__ import annotations
import asyncio
import ipaddress
import os
import socket
from urllib.parse import urlsplit

from app.people.safefetch import _ip_is_public
from .urls import registrable_domain

_TIMEOUT_MS = 20000


class BrowserFetcher:
    def __init__(self, allow_regs: set[str] | None = None, max_concurrent: int = 1, max_renders: int = 200,
                 overrides: dict | None = None, suffix_map: dict | None = None):
        self.allow_regs = allow_regs if allow_regs is not None else set()   # default: deny everything
        self.max_renders = max_renders
        self.renders = 0
        self._sem = asyncio.Semaphore(max_concurrent)
        self._overrides = overrides or {}          # fixture/test only: host -> ip
        self._suffix_map = suffix_map or {}        # fixture/test only: .tld -> ip
        self._pw = None
        self._browser = None
        self._available = None

    @property
    def available(self) -> bool:
        if self._available is None:
            try:
                import playwright.async_api  # noqa: F401
                self._available = True
            except ImportError:
                self._available = False
        return self._available

    def allow(self, reg: str):
        self.allow_regs.add(reg)

    def _host_ips(self, host: str) -> list[str]:
        if host in self._overrides:
            return [self._overrides[host]]
        for suf, ip in self._suffix_map.items():
            if host.endswith(suf):
                return [ip]
        try:
            return list(dict.fromkeys(i[4][0] for i in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)))
        except OSError:
            return []

    def _vet(self, url: str, allow_private: bool) -> bool:
        """Every browser request (page, redirect, subresource) passes here. Public IPs only."""
        try:
            sp = urlsplit(url)
        except ValueError:
            return False
        if sp.scheme not in ("http", "https") or not sp.hostname or sp.username or sp.password:
            return False
        if registrable_domain(sp.hostname) not in self.allow_regs:
            return False
        try:
            port=sp.port
        except ValueError:
            return False
        if not allow_private and port not in (None, 80, 443):
            return False
        ips = self._host_ips(sp.hostname)
        if not ips:
            return False
        return allow_private or all(_ip_is_public(i) for i in ips)

    async def _ensure_browser(self):
        if self._browser is None:
            from playwright.async_api import async_playwright
            self._pw = await async_playwright().start()
            args = ["--no-sandbox", "--disable-dev-shm-usage"]
            rules = [f"MAP {h} {ip}" for h, ip in self._overrides.items()] + \
                    [f"MAP *{suf} {ip}" for suf, ip in self._suffix_map.items()]   # fixture DNS: the browser resolves on its own
            if rules:
                args.append("--host-resolver-rules=" + ",".join(rules))
            executable = os.environ.get("SCOUTFORGE_CHROMIUM_PATH")
            self._browser = await self._pw.chromium.launch(args=args, **({"executable_path": executable} if executable else {}))

    async def render(self, url: str, allow_private: bool = False) -> str | None:
        """Rendered HTML of an allowlisted public page, or None when refused/failed."""
        reg = registrable_domain(urlsplit(url).hostname or "")
        if reg not in self.allow_regs or self.renders >= self.max_renders or not self._vet(url, allow_private):
            return None
        async with self._sem:
            if self.renders >= self.max_renders:
                return None
            self.renders += 1
            try:
                await self._ensure_browser()
                ctx = await self._browser.new_context(user_agent="ScoutForgeBot/0.1 (+https://github.com/meek72911/jobradar-intelligence; browser fallback for JS-only pages)")
                await ctx.route("**/*", lambda route: route.continue_() if route.request.method in ("GET", "HEAD") and self._vet(route.request.url, allow_private) else route.abort())
                page = await ctx.new_page()
                try:
                    await page.goto(url, wait_until="networkidle", timeout=_TIMEOUT_MS)
                    final = page.url
                    if not self._vet(final, allow_private) or registrable_domain(urlsplit(final).hostname or "") not in self.allow_regs:
                        return None                       # redirect left the allowlisted domain
                    return await page.content()
                finally:
                    await ctx.close()
            except Exception:
                return None

    async def aclose(self):
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()
        self._browser = self._pw = None
