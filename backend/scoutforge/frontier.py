"""Priority Frontier: Mercator-style two-level design, in memory, rebuilt from the persistent store on restart.

Front level: per-host priority heap (ranks URLs by expected research value).
Back level: ready-time heap of hosts (enforces per-host politeness delay and per-host in-flight cap).
Policies: fifo (BFS), priority (deterministic score), semantic (priority + keyword link-text boost).
No LLM is involved in scheduling."""
from __future__ import annotations
import heapq
import itertools
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

PAGE_TYPES = [  # (type, url regex, base value)
    ("jobs_detail", re.compile(r"/(jobs?|positions?|openings?|roles?|vacanc\w+)/[^/]+", re.I), 0.95),
    ("careers", re.compile(r"/(careers?|jobs|join(-us)?|work-with-us|open-positions|hiring)/?$", re.I), 0.9),
    ("team", re.compile(r"/(team|about|about-us|people|leadership|company)/?$", re.I), 0.6),
    ("contact", re.compile(r"/contact", re.I), 0.4),
    ("news", re.compile(r"/(news|blog|press|funding|announcements?)", re.I), 0.35),
    ("home", re.compile(r"^/?$"), 0.5),
]
SEMANTIC_TERMS = re.compile(r"career|job|hiring|join us|open (roles|positions)|work with us|engineer|we.re hiring|team|about", re.I)


def classify(url: str) -> tuple[str, float]:
    path = urlsplit(url).path or "/"
    for name, rx, v in PAGE_TYPES:
        if rx.search(path):
            return name, v
    return "other", 0.15


def score(url: str, depth: int, anchor: str = "", policy: str = "priority", est_cost: float = 1.0, stale_days: float = 0.0) -> float:
    ptype, base = classify(url)
    s = base
    s -= 0.07 * min(depth, 6)                      # shallow pages first
    s += min(stale_days / 30.0, 0.2)               # staleness for revisits
    s -= 0.05 * min(est_cost - 1.0, 2.0)           # cost penalty
    if policy == "semantic" and anchor and SEMANTIC_TERMS.search(anchor):
        s += 0.25
    return s


@dataclass
class Item:
    key: float
    seq: int
    url: str
    host: str
    depth: int = 0
    prio: float = 0.0
    row_id: int = 0
    born: int = 0          # host pop-counter when queued (for aging)


class Frontier:
    AGING = 0.05           # priority bonus per pop of the same host while an item waits: no starvation

    def __init__(self, policy: str = "priority", per_host_delay: float = 1.0, per_host_inflight: int = 1):
        assert policy in ("fifo", "priority", "semantic")
        self.policy, self.delay, self.cap = policy, per_host_delay, per_host_inflight
        self.q: dict[str, list[Item]] = {}
        self.pops: dict[str, int] = {}
        self.ready: list[tuple[float, int, str]] = []       # (ready_at, seq, host)
        self.next_ok: dict[str, float] = {}
        self.inflight: dict[str, int] = {}
        self.host_delay: dict[str, float] = {}
        self.queued_host: set[str] = set()
        self._seq = itertools.count()
        self.size = 0

    def push(self, url: str, depth: int = 0, anchor: str = "", row_id: int = 0, prio: float | None = None) -> None:
        host = urlsplit(url).netloc
        seq = next(self._seq)
        p = prio if prio is not None else score(url, depth, anchor, self.policy)
        self.q.setdefault(host, []).append(Item(float(seq), seq, url, host, depth, p, row_id, self.pops.get(host, 0)))
        self.size += 1
        if host not in self.queued_host and self.inflight.get(host, 0) < self.cap:
            self.queued_host.add(host)
            heapq.heappush(self.ready, (self.next_ok.get(host, 0.0), seq, host))

    def set_host_delay(self, host: str, d: float) -> None:
        self.host_delay[host] = max(d, self.delay)

    def pop_ready(self, now: float | None = None) -> Item | None:
        now = time.monotonic() if now is None else now
        while self.ready and self.ready[0][0] <= now:
            _, _, host = heapq.heappop(self.ready)
            self.queued_host.discard(host)
            q = self.q.get(host)
            if not q or self.inflight.get(host, 0) >= self.cap:
                continue
            if self.policy == "fifo":
                it = min(q, key=lambda i: i.seq)
            else:   # best priority plus aging; per-host queues are bounded by the domain budget so this scan is cheap
                pc = self.pops.get(host, 0)
                it = max(q, key=lambda i: (i.prio + self.AGING * (pc - i.born), -i.seq))
            q.remove(it)
            self.pops[host] = self.pops.get(host, 0) + 1
            self.size -= 1
            self.inflight[host] = self.inflight.get(host, 0) + 1
            self.next_ok[host] = now + self.host_delay.get(host, self.delay)
            return it
        return None

    def next_wait(self, now: float | None = None) -> float | None:
        now = time.monotonic() if now is None else now
        return max(0.0, self.ready[0][0] - now) if self.ready else None

    def done(self, host: str) -> None:
        self.inflight[host] = max(0, self.inflight.get(host, 1) - 1)
        if self.q.get(host) and host not in self.queued_host and self.inflight[host] < self.cap:
            self.queued_host.add(host)
            heapq.heappush(self.ready, (self.next_ok.get(host, 0.0), next(self._seq), host))

    def drop_hosts(self, hosts) -> int:
        """Remove every queued item for these hosts (budget exhausted). Returns the number dropped."""
        n = 0
        for h in hosts:
            q = self.q.get(h)
            if q:
                n += len(q); self.size -= len(q); q.clear()
        return n

    def __len__(self) -> int:
        return self.size
