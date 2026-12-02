"""Async HTTP fetcher with SSRF guard, pooled connections, DNS cache, per-IP caps, manual redirects (each hop re-vetted),
streaming size cap, conditional requests. Connection is pinned to the vetted IP by a custom resolver."""
from __future__ import annotations
import asyncio
import ipaddress
import socket
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import aiohttp
from aiohttp.abc import AbstractResolver

from app.people.safefetch import BlockedURL, _ip_is_public   # reuse the existing vetted SSRF primitives

UA = "ScoutForgeBot/0.1 (+https://github.com/meek72911/jobradar-intelligence; public business pages only; honors robots.txt)"
TEXT = ("text/", "application/json", "application/xml", "application/xhtml", "application/ld+json")


@dataclass
class Resp:
    url: str
    final_url: str = ""
    status: int = 0
    body: str = ""
    headers: dict = field(default_factory=dict)
    error: str = ""
    nbytes: int = 0
    latency_ms: float = 0.0
    hops: int = 0


class SafeResolver(AbstractResolver):
    def __init__(self, allow_private: bool = False, overrides: dict | None = None, suffix_map: dict | None = None):
        self.allow_private = allow_private
        self.overrides = overrides or {}
        self.suffix_map = suffix_map or {}        # e.g. {".test": "127.0.0.1"} for local fixtures only
        self.cache: dict[str, tuple[float, list[str]]] = {}
        self.dns_lookups = 0
        self.dns_sem = asyncio.Semaphore(24)

    async def resolve(self, host, port=0, family=socket.AF_INET):
        ips = None
        if self.allow_private:
            if host in self.overrides:
                ips = [self.overrides[host]]
            else:
                for suf, ip in self.suffix_map.items():
                    if host.endswith(suf):
                        ips = [ip]
        if ips is None:
            c = self.cache.get(host)
            if c and time.time() - c[0] < 300:
                ips = c[1]
            else:
                self.dns_lookups += 1
                try:
                    async with self.dns_sem:
                        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
                except socket.gaierror as e:
                    raise OSError("dns-nxdomain" if e.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", -5)) else "dns-transient")
                except OSError:
                    raise OSError("dns-transient")
                ips = list(dict.fromkeys(i[4][0] for i in infos))
                self.cache[host] = (time.time(), ips)
            if not self.allow_private and (not ips or not all(_ip_is_public(i) for i in ips)):
                raise OSError("blocked:private-ip")
        return [{"hostname": host, "host": ip, "port": port, "family": socket.AF_INET6 if ":" in ip else socket.AF_INET,
                 "proto": 0, "flags": 0} for ip in ips[:1]]

    async def close(self):
        pass


class _Null:
    async def __aenter__(self): return None
    async def __aexit__(self, *a): return False


class HostGate:
    """Enforces real per-host concurrency and request spacing for EVERY request (pages, robots.txt, redirect hops).
    Spacing is start-to-start; per-host delay can be raised (Crawl-delay) and is never capped."""
    def __init__(self, delay: float = 1.0, per_host: int = 1):
        self.delay, self.per_host = delay, per_host
        self.host_delay: dict[str, float] = {}
        self._sem: dict[str, asyncio.Semaphore] = {}
        self._next: dict[str, float] = {}
        self.max_inflight_seen: dict[str, int] = {}
        self._inflight: dict[str, int] = {}
        self.min_gap_seen: dict[str, float] = {}
        self._last_start: dict[str, float] = {}

    def set_delay(self, host: str, d: float):
        self.host_delay[host] = max(d, self.delay)
        if host in self._last_start:                      # apply immediately to the next request
            self._next[host] = max(self._next.get(host, 0.0), self._last_start[host] + self.host_delay[host])

    def slot(self, host: str):
        return _Slot(self, host)


class _Slot:
    def __init__(self, g: HostGate, host: str):
        self.g, self.h = g, host

    async def __aenter__(self):
        g, h = self.g, self.h
        sem = g._sem.setdefault(h, asyncio.Semaphore(g.per_host))
        await sem.acquire()
        wait = g._next.get(h, 0.0) - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        now = time.monotonic()
        g._next[h] = now + g.host_delay.get(h, g.delay)
        if h in g._last_start:
            gap = now - g._last_start[h]
            g.min_gap_seen[h] = min(g.min_gap_seen.get(h, 1e9), gap)
        g._last_start[h] = now
        g._inflight[h] = g._inflight.get(h, 0) + 1
        g.max_inflight_seen[h] = max(g.max_inflight_seen.get(h, 0), g._inflight[h])

    async def __aexit__(self, *a):
        self.g._inflight[self.h] -= 1
        self.g._sem[self.h].release()


class Fetcher:
    def __init__(self, *, concurrency: int = 64, per_host: int = 2, timeout: float = 10.0, max_bytes: int = 1_000_000,
                 max_redirects: int = 4, allow_private: bool = False, suffix_map: dict | None = None, allow_any_port: bool = False, gate: HostGate | None = None):
        self.gate = gate
        self.resolver = SafeResolver(allow_private, suffix_map=suffix_map)
        self.allow_private, self.allow_any_port = allow_private, allow_any_port
        self.max_bytes, self.max_redirects = max_bytes, max_redirects
        self.timeout = aiohttp.ClientTimeout(total=timeout, connect=min(5, timeout))
        self.conn = aiohttp.TCPConnector(resolver=self.resolver, limit=concurrency, limit_per_host=per_host, ttl_dns_cache=300,
                                         use_dns_cache=False, enable_cleanup_closed=True, keepalive_timeout=30)
        self.session: aiohttp.ClientSession | None = None

    async def __aenter__(self):
        self.session = aiohttp.ClientSession(connector=self.conn, timeout=self.timeout, auto_decompress=True,
                                             headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,text/plain;q=0.8,*/*;q=0.3"})
        return self

    async def __aexit__(self, *a):
        await self.session.close()

    def _vet(self, url: str) -> str | None:
        try:
            sp = urlsplit(url)
            _ = sp.port
        except ValueError:
            return "blocked:malformed-url"
        if sp.scheme not in ("http", "https"):
            return "blocked:bad-scheme"
        if sp.username or sp.password:
            return "blocked:userinfo"
        if not sp.hostname:
            return "blocked:no-host"
        port = sp.port or (443 if sp.scheme == "https" else 80)
        if port not in (80, 443) and not self.allow_any_port:
            return "blocked:bad-port"
        h = sp.hostname.lower()
        if not self.allow_private:
            lit = h.strip("[]")
            try:
                ip = ipaddress.ip_address(int(lit)) if lit.isdigit() else ipaddress.ip_address(lit)
                if not _ip_is_public(str(ip)):
                    return "blocked:private-ip"
            except ValueError:
                pass
        if not self.allow_private and (h == "localhost" or h.endswith((".localhost", ".local", ".internal", ".lan"))):
            return "blocked:blocked-host"
        return None

    async def fetch(self, url: str, etag: str = "", last_modified: str = "", max_bytes: int | None = None, robots_ok=None, max_redirects: int | None = None) -> Resp:
        r = Resp(url=url)
        t0 = time.perf_counter()
        cur = url
        mb = max_bytes or self.max_bytes
        mr = self.max_redirects if max_redirects is None else max_redirects
        for hop in range(mr + 1):
            err = self._vet(cur)
            if err:
                r.error = err; break
            if hop and robots_ok is not None and not await robots_ok(cur):
                r.error = "robots-disallowed-redirect"; break
            hdr = {}
            if hop == 0 and etag:
                hdr["If-None-Match"] = etag
            if hop == 0 and last_modified:
                hdr["If-Modified-Since"] = last_modified
            try:
                gate_cm = self.gate.slot(urlsplit(cur).netloc.lower()) if self.gate else _Null()
                async with gate_cm, self.session.get(cur, headers=hdr, allow_redirects=False) as resp:
                    r.status = resp.status
                    r.headers = {k.lower(): v for k, v in resp.headers.items() if k.lower() in ("etag", "last-modified", "content-type", "retry-after", "location", "x-robots-tag")}
                    if resp.status in (301, 302, 303, 307, 308):
                        loc = resp.headers.get("Location")
                        if not loc:
                            r.error = "bad-redirect"; break
                        cur = urljoin(cur, loc); r.hops = hop + 1
                        continue
                    r.final_url = cur
                    if resp.status == 304:
                        break
                    ct = (resp.headers.get("Content-Type") or "").lower()
                    if ct and not ct.startswith(TEXT):
                        r.error = "non-text-content"; break
                    buf = bytearray()
                    async for chunk in resp.content.iter_chunked(32768):
                        buf += chunk
                        if len(buf) > mb:
                            r.error = "too-large"; break
                    r.nbytes = len(buf)
                    r.body = bytes(buf[:mb]).decode("utf-8", errors="replace")
                    break
            except asyncio.TimeoutError:
                r.error = "timeout"; break
            except aiohttp.ClientConnectorError as e:
                r.error = "blocked:private-ip" if "blocked" in (str(e) + repr(getattr(e, "os_error", ""))) else "connect-error:" + type(e).__name__ + ":" + str(getattr(e, "os_error", e))[:50]; break
            except (aiohttp.ClientError, OSError) as e:
                r.error = "network:" + type(e).__name__; break
        else:
            r.error = "too-many-redirects"
        r.latency_ms = (time.perf_counter() - t0) * 1000
        return r
