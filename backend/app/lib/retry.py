import asyncio

from ..core.logging import log


class RetryableError(Exception):
    """Transient failure: safe to retry (network, timeout, selector-not-ready)."""


class FatalError(Exception):
    """Permanent failure: do not retry (bad credentials, form gone, blocked)."""


async def with_retry(fn, *, max_retries: int = 2, label: str = "op"):
    """PRD 8: max 2 retries, structured failure logging, no silent failures."""
    last = None
    for attempt in range(max_retries + 1):
        try:
            return await fn()
        except FatalError:
            raise
        except Exception as e:
            last = e
            log.warning(f"{label} attempt={attempt} failed: {type(e).__name__}: {e}")
            if attempt < max_retries:
                await asyncio.sleep(2**attempt)
    log.error(f"{label} exhausted after {max_retries} retries: {last}")
    raise RetryableError(f"{label} failed after {max_retries} retries: {last}")
