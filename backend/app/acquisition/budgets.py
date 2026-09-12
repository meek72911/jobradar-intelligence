"""Crawl budgets + per-domain throttle. Pure asyncio, no redis."""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any


class BudgetExceeded(Exception):
    """Raised by CrawlBudget.consume when a limit would trip."""

    def __init__(self, limit: str, message: str = ""):
        self.limit = limit
        super().__init__(message or f"budget exceeded: {limit}")


class CrawlBudget:
    """Tracks page/browser/llm/cost/time/concurrency ceilings."""

    def __init__(
        self,
        max_pages: int = 1000,
        max_browser_pages: int = 10,
        max_llm_calls: int = 100,
        max_seconds: float = 600.0,
        max_cost: float = 1000.0,
        max_concurrency: int = 4,
    ):
        self.max_pages = max_pages
        self.max_browser_pages = max_browser_pages
        self.max_llm_calls = max_llm_calls
        self.max_seconds = max_seconds
        self.max_cost = max_cost
        self.max_concurrency = max_concurrency
        self.used_pages = 0
        self.used_browser = 0
        self.used_llm = 0
        self.used_cost = 0.0

    def consume(
        self,
        pages: int = 0,
        browser: int = 0,
        llm: int = 0,
        cost: float = 0,
    ) -> dict[str, Any]:
        if self.used_pages + pages > self.max_pages:
            raise BudgetExceeded("max_pages", "budget exceeded: max_pages")
        if self.used_browser + browser > self.max_browser_pages:
            raise BudgetExceeded(
                "max_browser_pages", "budget exceeded: max_browser_pages"
            )
        if self.used_llm + llm > self.max_llm_calls:
            raise BudgetExceeded("max_llm_calls", "budget exceeded: max_llm_calls")
        if self.used_cost + cost > self.max_cost:
            raise BudgetExceeded("max_cost", "budget exceeded: max_cost")
        self.used_pages += pages
        self.used_browser += browser
        self.used_llm += llm
        self.used_cost += cost
        return self.summary()

    def elapsed_ok(self, started_monotonic: float, now: float) -> bool:
        return (now - started_monotonic) < self.max_seconds

    def summary(self) -> dict[str, Any]:
        return {
            "used_pages": self.used_pages,
            "used_browser": self.used_browser,
            "used_llm": self.used_llm,
            "used_cost": self.used_cost,
            "max_pages": self.max_pages,
            "max_browser_pages": self.max_browser_pages,
            "max_llm_calls": self.max_llm_calls,
            "max_seconds": self.max_seconds,
            "max_cost": self.max_cost,
            "max_concurrency": self.max_concurrency,
            "remaining_pages": self.max_pages - self.used_pages,
            "remaining_browser": self.max_browser_pages - self.used_browser,
            "remaining_llm": self.max_llm_calls - self.used_llm,
            "remaining_cost": self.max_cost - self.used_cost,
        }


class DomainThrottle:
    """Per-domain concurrency slots + min-interval with jitter.

    Single-loop async-safe: one asyncio.Lock/Semaphore per domain guards
    slots, plus a creation lock for the tables. note_error() doubles the
    per-domain interval up to 60s.
    """

    MAX_INTERVAL = 60.0

    def __init__(
        self,
        min_interval: float = 1.0,
        max_concurrency: int = 1,
        jitter: float = 0.1,
    ):
        self.min_interval = float(min_interval)
        self.max_concurrency = int(max_concurrency)
        self.jitter = float(jitter)
        self._locks: dict[str, asyncio.Lock] = {}
        self._slots: dict[str, asyncio.Semaphore] = {}
        self._last: dict[str, float] = {}
        self._interval: dict[str, float] = {}
        self._table_lock = asyncio.Lock()

    async def _entries(self, domain: str) -> Any:
        async with self._table_lock:
            if domain not in self._locks:
                self._locks[domain] = asyncio.Lock()
                self._slots[domain] = asyncio.Semaphore(self.max_concurrency)
                self._interval[domain] = self.min_interval
            return self._locks[domain], self._slots[domain]

    def interval_for(self, domain: str) -> float:
        return self._interval.get(domain, self.min_interval)

    async def acquire(self, domain: str) -> None:
        _lock, sem = await self._entries(domain)
        await sem.acquire()
        try:
            async with _lock:
                now = time.monotonic()
                last = self._last.get(domain)
                wait = 0.0
                if last is not None:
                    wait = self._interval.get(domain, self.min_interval) - (now - last)
                if wait > 0:
                    jitter = random.uniform(0, self.jitter) if self.jitter else 0.0
                    await asyncio.sleep(wait + jitter)
                self._last[domain] = time.monotonic()
        except Exception:
            sem.release()
            raise

    def release(self, domain: str) -> None:
        sem = self._slots.get(domain)
        if sem is None:
            return
        try:
            sem.release()
        except ValueError:
            pass

    def note_error(self, domain: str) -> float:
        cur = self._interval.get(domain, self.min_interval)
        nxt = min(cur * 2, self.MAX_INTERVAL)
        self._interval[domain] = nxt
        return nxt

    def note_success(self, domain: str) -> float:
        self._interval[domain] = self.min_interval
        return self.min_interval
