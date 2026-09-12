import asyncio
import random
import time

_last_hit: dict[str, float] = {}
MIN_INTERVAL = 2.0  # seconds per domain


async def throttle(domain: str):
    """Async throttle: never blocks the event loop (audit fix). Per-process memory;
    multi-worker deploys should move this to Redis."""
    now = time.time()
    last = _last_hit.get(domain, 0)
    wait = MIN_INTERVAL - (now - last)
    if wait > 0:
        await asyncio.sleep(wait + random.uniform(0, 1.0))  # jitter per PRD
    _last_hit[domain] = time.time()
