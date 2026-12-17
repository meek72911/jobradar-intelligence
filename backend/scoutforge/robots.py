"""RFC 9309 robots.txt: group matching on the product token, longest-match rule precedence (Allow wins ties),
'*' and '$' wildcards, percent-encoding normalisation, 500 KiB parse limit, Crawl-delay (non-standard, honoured, never capped).
Failure semantics: 2xx parse; 4xx 'unavailable' => allow, except 401/403 which we treat as disallow (conservative, RFC permits);
5xx/429/network error => 'unreachable' => disallow-all after one retry (RFC 9309 2.3.1.4). Redirects up to 5 hops are followed by the caller."""
from __future__ import annotations
import re
import time
from urllib.parse import quote, unquote, urlsplit

PRODUCT = "scoutforgebot"
MAX_BYTES = 500 * 1024


def _norm_path(p: str) -> str:
    return quote(unquote(p), safe="/%:@!$&'()*+,;=-._~?")


def _pattern(rule_path: str):
    rule_path = _norm_path(rule_path)
    anchored = rule_path.endswith("$")
    if anchored:
        rule_path = rule_path[:-1]
    rx = "".join(".*" if c == "*" else re.escape(c) for c in rule_path)
    return re.compile("^" + rx + ("$" if anchored else "")), len(rule_path)


class Policy:
    def __init__(self, text: str = "", *, allow_all: bool = False, deny_all: bool = False):
        self.allow_all, self.deny_all = allow_all, deny_all
        self.rules: list[tuple[bool, re.Pattern, int]] = []
        self.delay: float | None = None
        if not (allow_all or deny_all):
            self._parse(text[:MAX_BYTES])

    def _parse(self, text: str):
        groups: list[tuple[list[str], list[tuple[str, str]]]] = []
        agents, rules, in_agents = [], [], False
        for raw in text.replace("\r", "\n").split("\n"):
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            k, v = k.strip().lower(), v.strip()
            if k == "user-agent":
                if not in_agents:
                    agents, rules = [], []
                    groups.append((agents, rules))
                agents.append(v.lower()); in_agents = True
            elif k in ("allow", "disallow", "crawl-delay"):
                in_agents = False
                if groups:
                    rules.append((k, v))
        specific = [g for g in groups if any(a == PRODUCT for a in g[0])]
        star = [g for g in groups if "*" in g[0]]
        for ag, rl in (specific or star):       # rules of all matching groups are combined
            for k, v in rl:
                if k == "crawl-delay":
                    try:
                        self.delay = max(self.delay or 0.0, float(v))
                    except ValueError:
                        pass
                elif v == "" and k == "disallow":
                    continue                      # empty Disallow = allow everything
                elif v == "":
                    continue
                else:
                    rx, ln = _pattern(v)
                    self.rules.append((k == "allow", rx, ln))

    def allowed(self, url: str) -> bool:
        if self.deny_all:
            return False
        if self.allow_all:
            return True
        sp = urlsplit(url)
        path = _norm_path((sp.path or "/") + ("?" + sp.query if sp.query else ""))
        if sp.path == "/robots.txt":
            return True
        best_len, verdict = -1, True
        for allow, rx, ln in self.rules:
            if rx.match(path):
                if ln > best_len or (ln == best_len and allow):
                    best_len, verdict = ln, allow
        return verdict


class RobotsCache:
    def __init__(self, ttl: float = 3600.0, fail_ttl: float = 300.0):
        self.ttl, self.fail_ttl = ttl, fail_ttl
        self._c: dict[str, tuple[float, Policy, bool]] = {}
        self.fail: dict[str, int] = {}

    @staticmethod
    def origin(url: str) -> str:
        sp = urlsplit(url)
        return f"{sp.scheme}://{sp.netloc}".lower()

    def known(self, origin: str) -> bool:
        e = self._c.get(origin)
        return bool(e and time.time() - e[0] < (self.fail_ttl if e[2] else self.ttl))

    def set_from(self, origin: str, status: int | None, text: str = "") -> None:
        failed = False
        if status is None or status >= 500 or status == 429:
            self.fail[origin] = self.fail.get(origin, 0) + 1
            if self.fail[origin] < 2:                  # first failure: caller retries before treating as unreachable
                self._c.pop(origin, None)
                return
            pol, failed = Policy(deny_all=True), True
        elif 200 <= status < 300:
            self.fail.pop(origin, None); pol = Policy(text)
        elif status in (401, 403):
            pol = Policy(deny_all=True)
        else:                                          # 404 etc.: no robots => allowed
            self.fail.pop(origin, None); pol = Policy(allow_all=True)
        self._c[origin] = (time.time(), pol, failed)

    def allowed(self, url: str) -> bool:
        e = self._c.get(self.origin(url))
        return bool(e and e[1].allowed(url))

    def unreachable(self, url: str) -> bool:
        e = self._c.get(self.origin(url))
        return bool(e and e[2])

    def crawl_delay(self, url: str) -> float | None:
        e = self._c.get(self.origin(url))
        return e[1].delay if e else None

    def invalidate(self, origin: str):
        self._c.pop(origin, None)
