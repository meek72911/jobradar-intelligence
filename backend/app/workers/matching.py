from __future__ import annotations

import re
from datetime import datetime, timezone
from html import unescape
from urllib.parse import urlsplit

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


def _words(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold()))


_GENAI_AUTOMATION_ROLE = re.compile(
    r"(?:genai|gen ai|generative ai) automation engineer"
)
_GENAI_ENGINEER = re.compile(
    r"(?:junior |associate |entry level )?(?:genai|gen ai|generative ai) engineer"
    r"(?: \d+ (?:to )?\d+ ?(?:yrs?|years?))?"
)
_GENAI_BUILD = re.compile(
    r"\b(?:build|develop|design|deploy|implement|ship)\b[^.!?;:]{0,60}"
    r"\b(?:genai|generative ai|llms?|rag|ai agents?)\b"
)


def title_match(
    title: str, target_roles: list[str], description: str = ""
) -> tuple[bool, str | None]:
    normalized_title = _words(title or "")
    for role in target_roles:
        words = _words(role)
        if words and f" {words} " in f" {normalized_title} ":
            return True, role
        if _GENAI_AUTOMATION_ROLE.fullmatch(words) and _GENAI_ENGINEER.fullmatch(
            normalized_title
        ):
            text = _text(description)
            if re.search(r"\bautomation\b", text) and _GENAI_BUILD.search(text):
                return True, role
    return (True, None) if not target_roles else (False, None)


_INDIA = re.compile(
    r"\b(?:india|pune|mumbai|bengaluru|bangalore|delhi|gurugram|gurgaon|"
    r"hyderabad|chennai|noida|kolkata|ahmedabad)\b",
    re.IGNORECASE,
)
_US = r"(?:u\.?s(?:\.?a)?|united states(?: of america)?)"
_US_LOCATION = re.compile(rf"\b{_US}\b", re.IGNORECASE)
_WORLD = re.compile(r"\b(?:worldwide|globally|global remote|anywhere in the world)\b")
_REMOTE_REGION = re.compile(
    r"\b(?:remote(?: work)? (?:only )?(?:within|in|from)|"
    r"(?:must|need to|required to) (?:be (?:based|located)|reside|live) in|"
    r"(?:legally )?authori[sz]ed to work in)\s+([^\n.!?;]{1,120})"
)
_INDIA_EXCLUSION = re.compile(
    r"\b(?:except|excluding|outside|not (?:including|in|available in))\s+india\b"
)
_SENIOR_TITLE = re.compile(
    r"\b(?:sr|senior|staff|principal|lead|director|vp|head of|manager)\b", re.IGNORECASE
)
_INTERNSHIP = re.compile(
    r"\b(?:intern|internship|apprentice|apprenticeship)\b", re.IGNORECASE
)
_EXPERIENCE = re.compile(
    r"\b(\d{1,2})(?:\s*(?:[–-]|to)\s*\d{1,2})?\s*\+?\s*years?\s+"
    r"(?:of\s+)?(?:(?:relevant|professional|work|hands-on|industry|software|"
    r"engineering|development|technical|product|backend|frontend|full-stack|"
    r"platform|architecture|commercial|applied|ai|ml|data|machine|learning)\s+){0,6}"
    r"experience\b",
    re.IGNORECASE,
)
_EXPERIENCE_HEADING = re.compile(
    r"\b(?:(?P<optional>preferred qualifications?|nice to have|bonus points?|"
    r"optional qualifications?)|requirements|minimum qualifications?|"
    r"required qualifications?|qualifications|what you bring|"
    r"what we(?:'re| are) looking for)\b\s*:?"
)
_EMPLOYER_EXPERIENCE = re.compile(
    r"\b(?:our|the) (?:engineering )?(?:team|company|founders?|leadership|"
    r"engineers|employees) (?:has|have|brings?|combined with|with)\b[^.!?;]{0,45}$"
)


def _required_experience(text: str, match: re.Match[str]) -> bool:
    if re.match(
        r"\s*(?:(?:is|would be) )?(?:preferred|a plus|nice to have)\b",
        text[match.end() :],
    ):
        return False
    clause = re.split(r"[.!?;]", text[max(0, match.start() - 96) : match.start()])[-1]
    if _EMPLOYER_EXPERIENCE.search(clause):
        return False
    if re.search(r"\b(?:required|minimum|must have|at least)\b[^,]{0,25}$", clause):
        return True
    headings = list(_EXPERIENCE_HEADING.finditer(text, 0, match.start()))
    return not headings or not headings[-1].group("optional")


def _text(description: str) -> str:
    return " ".join(re.sub(r"<[^>]*>", " ", unescape(description)).casefold().split())


def _global_scope(value: str) -> bool:
    return bool(
        _WORLD.search(value)
        or _words(value) in {"anywhere", "global", "remote anywhere", "remote global"}
    )


def location_ok(
    posting_loc: str | None, allowed: list[str], description: str = "", home: str = ""
) -> bool:
    allowed = [value.strip().lower() for value in allowed if value.strip()]
    loc = (posting_loc or "").casefold()
    remote = bool(re.search(r"\b(?:remote|work from home)\b", loc))
    india = bool(_INDIA.search(" ".join([home, *allowed])))
    words = _words(loc)
    local_match = bool(words) and any(
        value != "remote"
        and (needle := _words(value))
        and f" {needle} " in f" {words} "
        for value in allowed
    )
    if not remote:
        if "india" in allowed or (india and not allowed):
            if _INDIA.search(loc):
                return True
            if not allowed:
                return False
        return (not allowed or local_match) and bool(loc)

    text = _text(description)
    regions = _REMOTE_REGION.findall(text)
    if india:
        if _INDIA_EXCLUSION.search(f"{loc} {text}"):
            return False
        if _US_LOCATION.search(loc) and not _INDIA.search(loc):
            return False
        if regions and any(not (_INDIA.search(r) or _global_scope(r)) for r in regions):
            return False
        return bool(_INDIA.search(loc) or _global_scope(loc) or regions)

    if _US_LOCATION.search(home):
        return not _INDIA.search(loc) or bool(_US_LOCATION.search(loc))
    if allowed == ["remote"] and not home.strip():
        return _global_scope(loc) or (
            bool(regions) and all(_global_scope(region) for region in regions)
        )
    return not allowed or "remote" in allowed or local_match


def _level_ok(title: str, description: str, seniority: str) -> bool:
    if seniority == "intern":
        return bool(_INTERNSHIP.search(title))
    if seniority in {"mid", "senior"} and _INTERNSHIP.search(title):
        return False
    if seniority != "entry":
        return True
    if _SENIOR_TITLE.search(title):
        return False
    text = _text(description)
    for match in _EXPERIENCE.finditer(text):
        if int(match.group(1)) >= 4 and _required_experience(text, match):
            return False
    return True


_DIRECT_ID = re.compile(r"direct:[0-9a-f]{64}")
_PUBLIC_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_ATS_HOSTS = (
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "myworkdayjobs.com",
    "workday.com",
)


def _direct_host(value: object) -> str | None:
    if (
        not isinstance(value, str)
        or not value
        or any(ch.isspace() or ord(ch) < 32 or ch == "\\" for ch in value)
    ):
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        return None
    if (
        parts.scheme != "https"
        or not host
        or parts.netloc.lower() != host
        or not _PUBLIC_HOST.fullmatch(host)
        or any(
            host == blocked or host.endswith("." + blocked) for blocked in _ATS_HOSTS
        )
    ):
        return None
    return host


def direct_careers_posting(posting: dict) -> bool:
    """Trust only records issued by the direct collector, on its verified careers host."""
    company = posting.get("companies")
    source_id = posting.get("ats_job_id")
    if (
        not isinstance(company, dict)
        or company.get("source") != "direct-careers"
        or company.get("ats_type") != "unknown"
        or not isinstance(source_id, str)
        or not _DIRECT_ID.fullmatch(source_id)
    ):
        return False
    employer_host = _direct_host(company.get("careers_url"))
    return bool(employer_host and employer_host == _direct_host(posting.get("url")))


def posting_eligible(posting: dict, profile: dict) -> bool:
    title = posting.get("title") or ""
    description = posting.get("jd_text") or ""
    home = " ".join(
        str(profile.get(key) or "") for key in ("location", "work_authorization")
    ).strip()
    return (
        posting.get("verification") == "VERIFIED"
        and title_match(title, profile.get("target_roles") or [], description)[0]
        and _level_ok(title, description, profile.get("seniority") or "")
        and location_ok(
            posting.get("location"), profile.get("locations") or [], description, home
        )
    )


def score_posting(
    posting: dict, profile: dict, now: datetime | None = None
) -> dict | None:
    """Pure: rule filters first, then score. Returns match row or None (filtered out)."""
    roles = profile.get("target_roles") or []
    hit, role = title_match(
        posting.get("title") or "", roles, posting.get("jd_text") or ""
    )
    if not hit:
        return None
    if not posting_eligible(posting, profile):
        return None
    co = posting.get("companies") or {}
    comp = competition_score(co.get("team_size"), days_old(posting, now))
    # Keep eligible Pune roles ahead of India-wide and global roles for India profiles.
    loc = posting.get("location") or ""
    india_profile = _INDIA.search(
        " ".join(
            [
                profile.get("location") or "",
                profile.get("work_authorization") or "",
                *(profile.get("locations") or []),
            ]
        )
    )
    geography = None
    if india_profile:
        geography = (
            "Pune"
            if re.search(r"\bpune\b", loc, re.IGNORECASE)
            else "India"
            if _INDIA.search(loc)
            else "Global"
        )
        tier = {"Pune": 2, "India": 1, "Global": 0}[geography]
        score = round(0.7 + 0.1 * tier + 0.09 * (1 - comp), 3)
    else:
        score = round(0.7 + 0.3 * (1 - comp), 3)
    description = " " + _words(posting.get("jd_text") or "") + " "
    overlap = [
        term for term in profile.get("resume_terms", []) if f" {term} " in description
    ]
    if overlap:
        # Preserve geography tiers while allowing evidence to outweigh the competition proxy.
        weight = min(1, len(overlap) / 3)
        ceiling = (
            0.799 if geography == "Global" else 0.899 if geography == "India" else 1.0
        )
        score = round(score + (ceiling - score) * weight, 3)
    return {
        "score": score,
        "reasons_json": {
            "rule": "title_keyword",
            "role": role,
            "competition": comp,
            "resume_terms_in_posting": overlap,
            "geography": geography,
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
    resumes = (
        sb.table("resumes")
        .select("source_text")
        .eq("user_id", user_id)
        .eq("variant_key", "base")
        .order("version", desc=True)
        .limit(1)
        .execute()
        .data
    )
    resume = _words((resumes[0].get("source_text") or "") if resumes else "")
    profile = {
        **profile,
        "resume_terms": [
            term
            for term in ("python", "fastapi", "rag", "automation", "ai agents", "llms")
            if f" {term} " in f" {resume} "
        ],
    }
    page_size = 200
    last_id = None
    n = 0
    while True:
        query = (
            sb.table("postings")
            .select(
                "id,title,location,jd_text,verification,posted_at,first_seen_at,url,ats_job_id,"
                "companies(name,team_size,source,ats_type,careers_url)"
            )
            .eq("verification", "VERIFIED")
            .order("id")
            .limit(page_size)
        )
        if last_id is not None:
            query = query.gt("id", last_id)
        postings = query.execute().data or []
        rows = []
        for posting in postings:
            if not direct_careers_posting(posting):
                continue
            match = score_posting(posting, profile)
            if match:
                rows.append({"user_id": user_id, "posting_id": posting["id"], **match})
        if rows:
            sb.table("matches").upsert(rows, on_conflict="user_id,posting_id").execute()
            n += len(rows)
        if len(postings) < page_size:
            break
        last_id = postings[-1]["id"]
    log.info(f"matching done for {user_id} matched={n}")
    return {"matched": n}
