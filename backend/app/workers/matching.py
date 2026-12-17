from __future__ import annotations

from datetime import datetime, timezone

from ..lib.eligibility import BAD, JUNIOR, geography, requirements

from ..core.logging import log
from ..core.supabase import single_or_none, supabase


def days_old(posting: dict, now: datetime | None = None) -> int | None:
    now = now or datetime.now(timezone.utc)
    raw = posting.get("posted_at") or posting.get("date_posted")
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (now - dt).days if dt <= now else None
    except (TypeError, ValueError):
        return None


def competition_score(team_size: int | None, age_days: int | None) -> float:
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
    age_term = 1.0 if age_days is None else min(age_days / 7.0, 1.0)
    return round(0.6 * age_term + 0.4 * size_term, 3)


def title_match(title: str, target_roles: list[str]) -> tuple[bool, str | None]:
    title_l = (title or "").lower()
    for r in target_roles:
        if r.lower() in title_l:
            return True, r
    return (True, None) if not target_roles else (False, None)


def location_ok(posting_loc: str | None, allowed: list[str]) -> bool:
    if not allowed:
        return True
    loc = (posting_loc or "").lower()
    if "remote" in loc:
        # Country-limited remote cannot match an unrelated location.
        if any(a.lower() in loc for a in allowed if a.lower() != "remote"):
            return True
        if loc.strip() == "remote":
            return False  # no regional eligibility evidence
        if geography(loc) == "India remote":
            return any(a.lower() in ("india", "pune", "bengaluru", "bangalore", "mumbai", "remote india") for a in allowed)
        return False
    return any(a.lower() in loc for a in allowed if a.lower() != "remote")


def score_posting(
    posting: dict, profile: dict, now: datetime | None = None
) -> dict | None:
    """Pure: rule filters first, then score. Returns match row or None (filtered out)."""
    roles = profile.get("target_roles") or []
    hit, role = title_match(posting.get("title", ""), roles)
    if not hit:
        return None
    if not location_ok(posting.get("location"), profile.get("locations") or []):
        return None
    level = str(profile.get("seniority") or "")
    if JUNIOR.search(level):
        if BAD.search(str(posting.get("title") or "")):
            return None
        _, exp, _ = requirements(posting.get("jd_text") or posting.get("description") or "")
        if any(n >= 2 for n, _ in exp):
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
    n, offset = 0, 0
    while True:
        postings = (sb.table("postings")
            .select("*, companies(name, team_size)")
            .order("id").range(offset, offset + 199).execute().data or [])
        if not postings:
            break
        batch = []
        for p in postings:
            row = score_posting(p, profile)
            if row:
                batch.append({"user_id": user_id, "posting_id": p["id"], **row})
        if batch:
            sb.table("matches").upsert(batch, on_conflict="user_id,posting_id").execute()
            n += len(batch)
        if len(postings) < 200:
            break
        offset += len(postings)
    log.info(f"matching done for {user_id} matched={n}")
    return {"matched": n}
