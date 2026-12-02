from __future__ import annotations

import re
from datetime import datetime, timezone
from html import unescape

from ..core.logging import log
from ..core.supabase import single_or_none, supabase


def days_old(posting: dict, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    raw = posting.get("posted_at") or posting.get("first_seen_at")
    if not raw:
        return 0
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (now - dt).days)
    except ValueError:
        return 0


def competition_score(team_size: int | None, age_days: int) -> float:
    """Lower = less competition. Fresh + small/recently funded wins (PRD 11 heuristic)."""
    try:
        size = (
            int(team_size)
            if team_size is not None and not isinstance(team_size, bool)
            else None
        )
    except (TypeError, ValueError):
        size = None
    size_term = 0.0 if (size if size is not None else 9999) < 200 else 1.0
    age_term = min(age_days / 7.0, 1.0)
    return round(0.6 * age_term + 0.4 * size_term, 3)


def title_match(title: str, target_roles: list[str]) -> tuple[bool, str | None]:
    title_l = (title or "").lower()
    for r in target_roles:
        if r.lower() in title_l:
            return True, r
    return (True, None) if not target_roles else (False, None)


_INDIA = re.compile(
    r"\b(?:india|pune|mumbai|bengaluru|bangalore|delhi|gurugram|gurgaon|"
    r"hyderabad|chennai|noida|kolkata|ahmedabad)\b",
    re.IGNORECASE,
)
_US = r"(?:u\.?s(?:\.?a)?|united states(?: of america)?)"
_US_LOCATION = re.compile(rf"\b{_US}\b", re.IGNORECASE)
_US_REMOTE_DESCRIPTION = re.compile(
    rf"\b(?:remote(?:\s+work)?\s+(?:only\s+)?(?:within|in|from)|"
    rf"must\s+(?:be (?:based|located)|reside|live)\s+in|"
    rf"(?:legally\s+)?authorized\s+to\s+work\s+in)\s+(?:the\s+)?{_US}\b"
    r"(?!\.?\s*(?:or|and|/|,)\s*(?:in |from )?india\b)"
    rf"|\b{_US}\s+only\b",
    re.IGNORECASE,
)


def location_ok(
    posting_loc: str | None, allowed: list[str], description: str = "", home: str = ""
) -> bool:
    allowed = [value.strip().lower() for value in allowed if value.strip()]
    loc = (posting_loc or "").lower()
    local_match = any(value != "remote" and value in loc for value in allowed)
    if not re.search(r"\bremote\b", loc):
        return not allowed or local_match
    regions = " ".join([home, *allowed])
    india = bool(_INDIA.search(regions))
    if not india and (
        not allowed or allowed != ["remote"] or _US_LOCATION.search(home)
    ):
        return True
    if _US_LOCATION.search(loc) and not (india and _INDIA.search(loc)):
        return False
    text = re.sub(r"<[^>]*>", " ", unescape(description))
    if _US_REMOTE_DESCRIPTION.search(" ".join(text.split())):
        return False
    return (
        local_match
        or loc.strip() == "remote"
        or (india and bool(_INDIA.search(loc)))
        or bool(re.search(r"\b(?:worldwide|global|anywhere)\b", loc))
    )


def posting_eligible(posting: dict, profile: dict) -> bool:
    return posting.get("verification") != "EXPIRED" and location_ok(
        posting.get("location"),
        profile.get("locations") or [],
        posting.get("jd_text") or "",
        profile.get("location") or "",
    )


def score_posting(
    posting: dict, profile: dict, now: datetime | None = None
) -> dict | None:
    """Pure: rule filters first, then score. Returns match row or None (filtered out)."""
    roles = profile.get("target_roles") or []
    hit, role = title_match(posting.get("title", ""), roles)
    if not hit:
        return None
    if not posting_eligible(posting, profile):
        return None
    co = posting.get("companies") or {}
    comp = competition_score(co.get("team_size"), days_old(posting, now))
    score = round(0.7 + (0.3 * (1 - comp)), 3)  # low competition boosts
    return {
        "score": score,
        "reasons_json": {
            "rule": "title_keyword",
            "role": role,
            "competition": comp,
            "title": posting.get("title"),
        },
    }


async def run_matching(user_id: str):
    """pgvector-ready rule pass (per-user). Writes matches with competition-aware scores."""
    sb = supabase()
    profile = single_or_none(sb.table("profiles").select("*").eq("user_id", user_id))
    if not profile:
        log.warning(f"no profile for {user_id}")
        return {"matched": 0}
    postings = (
        sb.table("postings")
        .select("*, companies(name, team_size)")
        .neq("verification", "EXPIRED")
        .order("last_seen_at", desc=True, nullsfirst=False)
        .order("id")
        .limit(200)
        .execute()
        .data
        or []
    )
    n = 0
    for p in postings:
        row = score_posting(p, profile)
        if not row:
            continue
        sb.table("matches").upsert(
            {"user_id": user_id, "posting_id": p["id"], **row},
            on_conflict="user_id,posting_id",
        ).execute()
        n += 1
    log.info(f"matching done for {user_id} matched={n}")
    return {"matched": n}
