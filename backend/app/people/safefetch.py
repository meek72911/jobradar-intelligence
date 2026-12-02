"""SSRF-safe, robots-respecting, rate-limited HTTP fetch. Pure stdlib.

Guards: http/https only, ports 80/443 only, no userinfo, every resolved IP must
be public (checked again on each redirect), connection pinned to the vetted IP
(defeats DNS rebinding), size cap, timeout, text-like content types only.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import threading
import time
import urllib.robotparser
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urljoin, urlsplit

USER_AGENT = "JobRadarBot/0.1 (+public business pages only; respects robots.txt)"
MAX_BYTES = 1_000_000
MAX_REDIRECTS = 4
TEXT_TYPES = (
    "text/",
    "application/json",
    "application/xml",
    "application/xhtml",
    "application/ld+json",
)


def _strip_default_port(u: str) -> str:
    return (
        u.replace(":443/", "/", 1)
        if u.startswith("https://")
        else (u.replace(":80/", "/", 1) if u.startswith("http://") else u)
    )


class BlockedURL(Exception):
    pass


@dataclass
class FetchResult:
    url: str
    final_url: str = ""
    status: int = 0
    text: str = ""
    content_type: str = ""
    fetched_at: str = ""
    error: str = ""  # "" when ok; else short machine reason
    robots_blocked: bool = False

    @property
    def ok(self) -> bool:
        return not self.error and 200 <= self.status < 300


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _ip_is_public(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return not (
        a.is_private
        or a.is_loopback
        or a.is_link_local
        or a.is_multicast
        or a.is_reserved
        or a.is_unspecified
        or not a.is_global
    )


def resolve_public(host: str) -> str:
    """Return one vetted public IP for host, or raise BlockedURL."""
    h = host.lower().rstrip(".")
    if (
        not h
        or h == "localhost"
        or h.endswith((".localhost", ".local", ".internal", ".lan"))
    ):
        raise BlockedURL("blocked-host")
    try:  # literal IP
        ipaddress.ip_address(h.strip("[]"))
        literal = h.strip("[]")
        if not _ip_is_public(literal):
            raise BlockedURL("private-ip")
        return literal
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(h, None, proto=socket.IPPROTO_TCP)
    except OSError:
        raise BlockedURL("dns-failure")
    ips = [i[4][0] for i in infos]
    if not ips:
        raise BlockedURL("dns-failure")
    for ip in ips:
        if not _ip_is_public(ip):
            raise BlockedURL("private-ip")
    return ips[0]


def validate_url(url: str) -> tuple[str, str, int, str]:
    """-> (scheme, host, port, path_qs) or raise BlockedURL. No network except DNS."""
    sp = urlsplit(url)
    if sp.scheme not in ("http", "https"):
        raise BlockedURL("bad-scheme")
    if sp.username or sp.password:
        raise BlockedURL("userinfo")
    host = sp.hostname or ""
    port = sp.port or (443 if sp.scheme == "https" else 80)
    if port not in (80, 443):
        raise BlockedURL("bad-port")
    path = sp.path or "/"
    if sp.query:
        path += "?" + sp.query
    return sp.scheme, host, port, path


class _Pinned:
    @staticmethod
    def conn(scheme: str, host: str, port: int, ip: str, timeout: float):
        if scheme == "https":
            ctx = ssl.create_default_context()

            class C(http.client.HTTPSConnection):
                def connect(self):
                    sock = socket.create_connection((ip, port), timeout=timeout)
                    self.sock = ctx.wrap_socket(sock, server_hostname=host)

            return C(host, port, timeout=timeout)

        class H(http.client.HTTPConnection):
            def connect(self):
                self.sock = socket.create_connection((ip, port), timeout=timeout)

        return H(host, port, timeout=timeout)


class SafeFetcher:
    def __init__(
        self,
        min_interval: float = 1.0,
        timeout: float = 12.0,
        respect_robots: bool = True,
    ):
        self.min_interval = min_interval
        self.timeout = timeout
        self.respect_robots = respect_robots
        self._last: dict[str, float] = {}
        self._robots: dict[str, Optional[urllib.robotparser.RobotFileParser]] = {}
        self._lock = threading.Lock()
        self.request_count = 0

    def _throttle(self, host: str) -> None:
        with self._lock:
            wait = self.min_interval - (time.time() - self._last.get(host, 0))
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.time()

    def _raw(self, url: str, *, max_bytes: int = MAX_BYTES) -> FetchResult:
        res = FetchResult(url=url, fetched_at=now_iso())
        cur = _strip_default_port(url)
        for _ in range(MAX_REDIRECTS + 1):
            try:
                scheme, host, port, path = validate_url(cur)
                ip = resolve_public(host)
            except BlockedURL as e:
                res.error = f"blocked:{e}"
                return res
            self._throttle(host)
            self.request_count += 1
            try:
                c = _Pinned.conn(scheme, host, port, ip, self.timeout)
                c.request(
                    "GET",
                    path,
                    headers={
                        "Host": host,
                        "User-Agent": USER_AGENT,
                        "Accept": "text/html,application/json;q=0.9,*/*;q=0.5",
                        "Accept-Encoding": "identity",
                    },
                )
                r = c.getresponse()
                status = r.status
                if status in (301, 302, 303, 307, 308):
                    loc = r.getheader("Location") or ""
                    c.close()
                    if not loc:
                        res.error = "bad-redirect"
                        return res
                    cur = _strip_default_port(urljoin(cur, loc))
                    continue
                ctype = (r.getheader("Content-Type") or "").lower()
                res.status, res.content_type, res.final_url = status, ctype, cur
                if not any(ctype.startswith(t) for t in TEXT_TYPES) and ctype:
                    res.error = "non-text-content"
                    c.close()
                    return res
                body = r.read(max_bytes + 1)
                c.close()
                if len(body) > max_bytes:
                    body = body[:max_bytes]
                    res.error = "truncated-too-large"
                res.text = body.decode("utf-8", errors="replace")
                return res
            except (OSError, http.client.HTTPException, ssl.SSLError) as e:
                res.error = f"network:{type(e).__name__}"
                return res
        res.error = "too-many-redirects"
        return res

    def _robots_ok(self, url: str) -> bool:
        sp = urlsplit(url)
        key = f"{sp.scheme}://{sp.netloc}"
        if key not in self._robots:
            r = self._raw(key + "/robots.txt", max_bytes=200_000)
            rp: Optional[urllib.robotparser.RobotFileParser] = (
                urllib.robotparser.RobotFileParser()
            )
            if r.error.startswith("blocked") or r.error.startswith("network"):
                rp = None  # cannot confirm: be conservative
            elif r.status == 200:
                rp.parse(r.text.splitlines())
            elif 400 <= r.status < 500:
                rp.parse([])  # no robots file: allowed
            else:
                rp = None
            self._robots[key] = rp
        rp = self._robots[key]
        return bool(rp and rp.can_fetch(USER_AGENT, url))

    def get(
        self, url: str, *, robots: Optional[bool] = None, max_bytes: int = MAX_BYTES
    ) -> FetchResult:
        use = self.respect_robots if robots is None else robots
        if use and not self._robots_ok(url):
            return FetchResult(
                url=url,
                fetched_at=now_iso(),
                error="robots-disallowed",
                robots_blocked=True,
            )
        return self._raw(url, max_bytes=max_bytes)
