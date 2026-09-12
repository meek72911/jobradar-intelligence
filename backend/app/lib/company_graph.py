"""Startup/company graph (§5-6, §13-14): funding signals, momentum compute,
company record assembly. Signals, never promises (§6)."""

from __future__ import annotations

import re
from datetime import datetime, timezone

FUNDING_RE = re.compile(
    r"(?:raised|raises|raising|closed|announced|secured)\s+(\$[\d.,]+\s*[mbk]?)",
    re.IGNORECASE,
)
ROUND_RE = re.compile(
    r"\b(pre-seed|seed|series\s+[a-d]|angel|bridge|grant)\b(?:\s+(?:round|funding|raise))?",
    re.IGNORECASE,
)


def funding_signal(text: str) -> dict | None:
    """Company-discovery signal from funding news. Returns signal or None."""
    if not text:
        return None
    amount = FUNDING_RE.search(text)
    round_m = ROUND_RE.search(text)
    if not (amount or round_m):
        return None
    return {
        "type": "funding",
        "amount": amount.group(1) if amount else None,
        "round": round_m.group(0).strip() if round_m else None,
        "quote": text.strip()[:200],
    }


def compute_momentum(postings: list[dict], now: datetime | None = None) -> dict:
    """§7/§20/§32: active roles, added 24h/7d, engineering openings -> momentum."""
    from .opportunity import hiring_momentum

    now = now or datetime.now(timezone.utc)

    def age_h(p):
        for k in ("posted_at", "first_seen_at"):
            raw = p.get(k)
            if not raw:
                continue
            try:
                dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return max(0.0, (now - dt).total_seconds() / 3600)
            except ValueError:
                continue
        return None

    eng = sum(
        1
        for p in postings
        if re.search(
            r"engineer|developer|ml\b|ai\b|data|platform|backend|frontend|devops|sre",
            (p.get("title") or ""),
            re.IGNORECASE,
        )
    )
    ages = [a for p in postings for a in [age_h(p)] if a is not None]
    stats = {
        "active_jobs": len(postings),
        "added_24h": sum(1 for a in ages if a <= 24),
        "added_7d": sum(1 for a in ages if a <= 168),
        "eng_openings": eng,
    }
    return {**stats, **hiring_momentum(stats)}


def assemble_company(
    name: str,
    website: str = "",
    careers_url: str = "",
    ats: dict | None = None,
    funding: dict | None = None,
) -> dict:
    """§14 company graph node: website -> careers -> ATS -> funding -> activity."""
    ats = ats or {}
    return {
        "name": (name or "").strip(),
        "website": website,
        "careers_url": careers_url,
        "ats_type": ats.get("ats_type", "unknown"),
        "ats_board_token": ats.get("board_hint"),
        "funding": funding,
        "source": "company-graph",
    }
