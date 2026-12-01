"""Per-host robots.txt cache. Unknown/unreachable robots => disallow (conservative). Honors Crawl-delay."""
from __future__ import annotations
import time
import urllib.robotparser
from urllib.parse import urlsplit

UA = "ScoutForgeBot"


class RobotsCache:
    def __init__(self, ttl: float = 3600.0):
        self.ttl = ttl
        self._c: dict[str, tuple[float, urllib.robotparser.RobotFileParser | None]] = {}
        self.fail: dict[str, int] = {}

    @staticmethod
    def origin(url: str) -> str:
        sp = urlsplit(url)
        return f"{sp.scheme}://{sp.netloc}"

    def known(self, origin: str) -> bool:
        e = self._c.get(origin)
        return bool(e and time.time() - e[0] < self.ttl)

    def set_from(self, origin: str, status: int | None, text: str = "") -> None:
        if status is None:                   # fetch error (timeout/DNS/connect): not a policy answer; caller retries then gives up
            self.fail[origin] = self.fail.get(origin, 0) + 1
            if self.fail[origin] < 2:
                self._c.pop(origin, None)
                return
        if status is None or status >= 500 or status == 429:
            rp = None                       # cannot confirm: disallow
        elif status == 200:
            rp = urllib.robotparser.RobotFileParser(); rp.parse(text.splitlines())
        elif status in (401, 403):
            rp = urllib.robotparser.RobotFileParser(); rp.parse(["User-agent: *", "Disallow: /"])
        else:                                # 404 etc: no robots file => allowed
            rp = urllib.robotparser.RobotFileParser(); rp.parse([])
        self._c[origin] = (time.time(), rp)

    def allowed(self, url: str) -> bool:
        e = self._c.get(self.origin(url))
        return bool(e and e[1] and e[1].can_fetch(UA, url))

    def crawl_delay(self, url: str) -> float | None:
        e = self._c.get(self.origin(url))
        if e and e[1]:
            d = e[1].crawl_delay(UA)
            return float(d) if d else None
        return None
