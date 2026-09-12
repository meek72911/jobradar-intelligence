"""Shared Playwright adapter primitives. Per-user execution, shared code (PRD 6-7)."""

from __future__ import annotations

from ..core.logging import log
from ..lib.retry import with_retry

CONFIRM_WORDS = [
    "thank you",
    "application received",
    "successfully submitted",
    "we'll be in touch",
]


class AdapterError(Exception):
    pass


class FormStateStore:
    """Partial form-fill state: resume broken runs, don't restart (PRD 8)."""

    def __init__(self):
        self._mem: dict = {}

    async def save(self, key: str, state: dict):
        self._mem[key] = state
        log.info(f"form-state saved {key} step={state.get('step')}")

    async def load(self, key: str) -> dict | None:
        return self._mem.get(key)


async def fill_first(
    page, selectors: list[str], value: str, step: str, attempts: list
) -> bool:
    """Try selectors in order; log which one worked. Returns False if none matched."""
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if await loc.count() > 0:
                await loc.first.fill(value)
                attempts.append(f"{step}: filled via {sel}")
                return True
        except Exception as e:
            attempts.append(f"{step}: {sel} failed ({type(e).__name__})")
    attempts.append(f"{step}: NO selector matched")
    return False


async def upload_resume(
    page, selectors: list[str], pdf_path: str, attempts: list
) -> bool:
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if await loc.count() > 0:
                await loc.first.set_input_files(pdf_path)
                attempts.append(f"resume: uploaded via {sel}")
                return True
        except Exception as e:
            attempts.append(f"resume: {sel} failed ({type(e).__name__})")
    attempts.append("resume: NO file input matched")
    return False


async def looks_submitted(page) -> bool:
    try:
        text = (await page.content()).lower()
        return any(w in text for w in CONFIRM_WORDS)
    except Exception:
        return False


async def run_with_attempts(label: str, fn):
    """Run adapter fn(page)->attempts with PRD retry policy; returns (ok, attempts)."""
    attempts: list[str] = []
    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        return False, [f"{label}: playwright not installed ({e})"]
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            try:
                ctx = await browser.new_context()
                page = await ctx.new_page()
                ok = await with_retry(lambda: fn(page, attempts), label=label)
                return bool(ok), attempts
            finally:
                await browser.close()
    except Exception as e:
        attempts.append(f"{label}: fatal {type(e).__name__}: {e}")
        return False, attempts
