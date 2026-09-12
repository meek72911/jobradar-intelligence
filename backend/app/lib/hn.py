"""HN 'Who is hiring' feed (Lane C3) — startup-dense, salary-included, pre-filtered
low-competition signal. Public Algolia API, no key."""

from __future__ import annotations

import re

import httpx

from ..core.logging import log

ALGOLIA = "http://hn.algolia.com/api/v1"


def parse_hn_comment(text: str) -> dict | None:
    """First line ~ company | roles | location; first URL ~ apply link."""
    if not text or len(text.strip()) < 20:
        return None
    urls = re.findall(r"https?://[^\s)>\"]+", text)
    first_line = text.strip().split("\n")[0][:160]
    if not re.search(
        r"hiring|engineer|developer|role|remote|onsite|hybrid",
        text[:400],
        re.IGNORECASE,
    ):
        return None
    return {
        "company_hint": first_line,
        "url": urls[0] if urls else "",
        "text": text[:800],
    }


async def fetch_whoishiring(
    client: httpx.AsyncClient | None = None, max_comments: int = 200
) -> list[dict]:
    """Latest monthly hiring thread -> parsed company posts."""
    owned = client is None
    c = client or httpx.AsyncClient(timeout=30)
    try:
        r = await c.get(
            f"{ALGOLIA}/search",
            params={
                "query": "Ask HN: Who is hiring?",
                "tags": "story",
                "hitsPerPage": 3,
            },
        )
        r.raise_for_status()
        hits = r.json().get("hits", [])
        if not hits:
            return []
        thread = max(hits, key=lambda h: h.get("created_at_i", 0))
        t = await c.get(f"{ALGOLIA}/items/{thread['objectID']}")
        t.raise_for_status()
        out = []
        for comment in (t.json().get("children") or [])[:max_comments]:
            parsed = parse_hn_comment(comment.get("text") or "")
            if parsed:
                out.append(parsed)
        log.info(f"hn hiring thread {thread['objectID']}: {len(out)} company posts")
        return out
    except Exception as e:
        log.warning(f"hn hiring fetch failed: {e}")
        return []
    finally:
        if owned:
            await c.aclose()
