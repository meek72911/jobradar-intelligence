"""Lane D: cached-act layer. Deterministic first, cached selector second, full list last.
Pays LLM/first-run cost once per form shape, then runs cheap — until the shape changes."""

from __future__ import annotations

from ..core.logging import log


class ActionCache:
    """Per-company winning selectors. Persisted to company_form_maps by the caller."""

    def __init__(self, initial: dict | None = None):
        self.winners: dict[str, str] = dict(initial or {})

    def get(self, key: str) -> str | None:
        return self.winners.get(key)

    def record(self, key: str, selector: str):
        if self.winners.get(key) != selector:
            self.winners[key] = selector
            log.info(f"act-cache learned {key} -> {selector}")


async def act_cached(
    page,
    cache: ActionCache,
    key: str,
    selectors: list[str],
    action: str,
    value: str = "",
    attempts: list | None = None,
) -> bool:
    """Try cached winner, then remaining selectors in order. Records new winners."""
    attempts = attempts if attempts is not None else []
    ordered = ([cache.get(key)] if cache.get(key) else []) + [
        s for s in selectors if s != cache.get(key)
    ]
    for sel in ordered:
        try:
            loc = page.locator(sel)
            if await loc.count() > 0:
                if action == "fill":
                    await loc.first.fill(value)
                elif action == "click":
                    await loc.first.click()
                elif action == "upload":
                    await loc.first.set_input_files(value)
                else:
                    raise ValueError(f"unknown action {action}")
                cache.record(key, sel)
                attempts.append(f"{key}: {action} via {sel}")
                return True
        except Exception as e:
            attempts.append(f"{key}: {sel} failed ({type(e).__name__})")
    attempts.append(f"{key}: NO selector matched")
    return False
