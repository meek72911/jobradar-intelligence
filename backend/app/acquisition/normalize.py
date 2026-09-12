"""NORMALIZE slice: raw ATS / JSON-LD / HTML payloads -> canonical Job model.

Pure stdlib only. No app imports, no network.
Python 3.9 compatible (no ``X | Y`` annotations).
"""

from __future__ import annotations

import datetime
import hashlib
import re
from typing import Any, Optional

Provenance = dict[str, Any]

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def prov(
    value: Any,
    source: str,
    source_url: str = "",
    method: str = "",
    confidence: float = 0.0,
    verified: bool = False,
) -> dict[str, Any]:
    """Build a Provenance dict for one field."""
    return {
        "value": value,
        "source": source,
        "source_url": source_url,
        "method": method,
        "confidence": confidence,
        "verified": verified,
    }


FLAT_KEYS = (
    "id",
    "canonical_url",
    "source",
    "source_job_id",
    "source_occurrences",
    "company_id",
    "company_name",
    "title",
    "description",
    "responsibilities",
    "requirements",
    "preferred_qualifications",
    "skills",
    "experience_min",
    "experience_max",
    "education",
    "employment_type",
    "remote_type",
    "locations",
    "salary",
    "salary_min",
    "salary_max",
    "currency",
    "date_posted",
    "valid_through",
    "application_url",
    "ats_type",
    "status",
    "first_seen_at",
    "last_seen_at",
    "last_changed_at",
    "extraction_version",
    "confidence",
    "evidence",
)


def _base_job() -> dict[str, Any]:
    return {
        "id": None,
        "canonical_url": "",
        "source": "",
        "source_job_id": None,
        "source_occurrences": 1,
        "company_id": None,
        "company_name": "",
        "title": "",
        "description": "",
        "responsibilities": "",
        "requirements": "",
        "preferred_qualifications": "",
        "skills": [],
        "experience_min": None,
        "experience_max": None,
        "education": "",
        "employment_type": "",
        "remote_type": "",
        "locations": [],
        "salary": None,
        "salary_min": None,
        "salary_max": None,
        "currency": "USD",
        "date_posted": None,
        "valid_through": None,
        "application_url": "",
        "ats_type": "unknown",
        "status": "raw",
        "first_seen_at": None,
        "last_seen_at": None,
        "last_changed_at": None,
        "extraction_version": 1,
        "confidence": 0.0,
        "evidence": {},
    }


def _strip_html(text: Any) -> str:
    if text is None:
        return ""
    s = str(text)
    if "<" in s and ">" in s:
        s = TAG_RE.sub(" ", s)
    s = WS_RE.sub(" ", s).strip()
    return s


def _str_or_empty(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return ""
    return str(value).strip()


def _str_or_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    s = str(value).strip()
    return s if s else None


def _lever_date_ms(created: Any) -> Optional[str]:
    if isinstance(created, bool):
        return None
    if isinstance(created, (int, float)):
        try:
            dt = datetime.datetime.fromtimestamp(
                float(created) / 1000, tz=datetime.timezone.utc
            )
            return dt.isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _parse_iso(raw: Any) -> Optional[datetime.datetime]:
    if not raw or isinstance(raw, bool):
        return None
    try:
        s = str(raw).strip().replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None


def _local_normalize_ld(node: dict[str, Any]) -> dict[str, Any]:
    """Tiny local JSON-LD JobPosting mapping (same SHAPE as canonical.normalize_ld)."""
    if not isinstance(node, dict):
        return {}
    org = node.get("hiringOrganization") or {}
    employer = ""
    if isinstance(org, dict):
        employer = _str_or_empty(org.get("name"))
    loc = node.get("jobLocation") or {}
    addr: Any = {}
    if isinstance(loc, dict):
        addr = loc.get("address") or {}
        if not isinstance(addr, dict):
            addr = {}
    elif isinstance(loc, list) and loc and isinstance(loc[0], dict):
        addr = loc[0].get("address") or loc[0]
        if not isinstance(addr, dict):
            addr = {}
    parts = []
    if isinstance(addr, dict):
        for k in ("addressLocality", "addressRegion", "addressCountry"):
            v = _str_or_empty(addr.get(k))
            if v:
                parts.append(v)
    remote = node.get("jobLocationType") == "TELECOMMUTE"
    location = ", ".join(parts) or ("Remote" if remote else "")
    salary = node.get("baseSalary") or {}
    sval: Any = {}
    if isinstance(salary, dict):
        sval = salary.get("value") or {}
        if not isinstance(sval, dict):
            sval = {}
    salary_min = sval.get("minValue") if isinstance(sval, dict) else None
    salary_max = sval.get("maxValue") if isinstance(sval, dict) else None
    # Numeric strings stay as-is; unknowns stay None.
    return {
        "title": _str_or_empty(node.get("title")),
        "employer": employer,
        "location": location,
        "remote": bool(remote),
        "salary_min": salary_min,
        "salary_max": salary_max,
        "posted_at": _str_or_none(node.get("datePosted")),
        "description": _strip_html(node.get("description") or "")[:4000],
        "url": _str_or_empty(node.get("url")),
        "identifier": node.get("identifier"),
    }


def _company_from_raw(raw: dict[str, Any], payload: dict[str, Any]) -> str:
    for bag in (raw, payload):
        if not isinstance(bag, dict):
            continue
        for k in ("company_name", "company", "employer"):
            v = bag.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
            if isinstance(v, dict) and isinstance(v.get("name"), str):
                name = v["name"].strip()
                if name:
                    return name
    return ""


def normalize_job(raw: dict[str, Any], *, origin: dict[str, Any]) -> dict[str, Any]:
    """Normalize one raw payload into ``{"job": flat, "provenance": {...}}``.

    ``raw`` carries ambient context (e.g. company_name). ``origin`` is
    ``{"kind": greenhouse|lever|ashby|workday|jsonld|html, "payload": dict}``.
    Unknowns stay ``None``/``""`` -- never guessed.
    """
    raw = raw if isinstance(raw, dict) else {}
    origin = origin if isinstance(origin, dict) else {}
    kind = str(origin.get("kind") or "").lower().strip()
    payload = origin.get("payload") or {}
    if not isinstance(payload, dict):
        payload = {}

    job = _base_job()
    job["source"] = kind
    if kind in ("greenhouse", "lever", "ashby", "workday"):
        job["ats_type"] = kind
    else:
        job["ats_type"] = "unknown"

    method = f"normalize:{kind or 'unknown'}"
    company_name = _company_from_raw(raw, payload)

    title = ""
    description = ""
    locations: list[str] = []
    url = ""
    source_job_id: Optional[str] = None
    date_posted: Optional[str] = None
    salary_min: Optional[Any] = None
    salary_max: Optional[Any] = None
    remote_type = ""

    if kind == "greenhouse":
        sid = payload.get("id")
        source_job_id = str(sid) if sid is not None else None
        title = _str_or_empty(payload.get("title"))
        loc = payload.get("location") or {}
        loc_name = ""
        if isinstance(loc, dict):
            loc_name = _str_or_empty(loc.get("name"))
        elif isinstance(loc, str):
            loc_name = loc.strip()
        if loc_name:
            locations = [loc_name]
        url = _str_or_empty(payload.get("absolute_url"))
        description = _strip_html(payload.get("content") or "")
        date_posted = _str_or_none(
            payload.get("first_published") or payload.get("updated_at")
        )
    elif kind == "lever":
        sid = payload.get("id")
        source_job_id = str(sid) if sid not in (None, "") else None
        title = _str_or_empty(payload.get("text"))
        cats = payload.get("categories") or {}
        loc_name = ""
        if isinstance(cats, dict):
            loc_name = _str_or_empty(cats.get("location"))
        if loc_name:
            locations = [loc_name]
        url = _str_or_empty(payload.get("hostedUrl"))
        description = _strip_html(
            payload.get("descriptionPlain") or payload.get("description") or ""
        )
        created = payload.get("createdAt")
        if isinstance(created, (int, float)) and not isinstance(created, bool):
            date_posted = _lever_date_ms(created)
        else:
            date_posted = _str_or_none(created)
    elif kind == "ashby":
        sid = payload.get("id")
        source_job_id = str(sid) if sid not in (None, "") else None
        title = _str_or_empty(payload.get("title"))
        loc_name = _str_or_empty(payload.get("locationName") or payload.get("location"))
        if loc_name:
            locations = [loc_name]
        url = _str_or_empty(payload.get("jobUrl") or payload.get("url"))
        description = _strip_html(
            payload.get("descriptionPlain")
            or payload.get("descriptionHtml")
            or payload.get("description")
            or ""
        )
        date_posted = _str_or_none(
            payload.get("publishedAt") or payload.get("postedAt")
        )
    elif kind == "workday":
        title = _str_or_empty(payload.get("title"))
        loc_text = _str_or_empty(
            payload.get("locationsText") or payload.get("location")
        )
        if loc_text:
            locations = [loc_text]
        path = _str_or_empty(
            payload.get("externalPath") or payload.get("external_path")
        )
        url = _str_or_empty(payload.get("url") or payload.get("absolute_url"))
        if path:
            segs = path.strip("/").split("/")
            if segs and segs[-1]:
                source_job_id = segs[-1][:120]
            if not url:
                url = path if path.startswith("http") else ""
        else:
            sid = payload.get("id") or payload.get("ats_job_id")
            source_job_id = str(sid) if sid not in (None, "") else None
        description = _strip_html(
            payload.get("description") or payload.get("jd_text") or ""
        )
        date_posted = _str_or_none(
            payload.get("posted_at") or payload.get("date_posted")
        )
    elif kind == "jsonld":
        mapped = _local_normalize_ld(payload)
        title = mapped.get("title", "")
        if mapped.get("employer"):
            company_name = mapped["employer"]
        if mapped.get("location"):
            locations = [mapped["location"]]
        url = mapped.get("url", "")
        if not url:
            url = _str_or_empty(raw.get("url") or payload.get("jobUrl"))
        description = mapped.get("description", "")
        date_posted = mapped.get("posted_at")
        salary_min = mapped.get("salary_min")
        salary_max = mapped.get("salary_max")
        if mapped.get("remote"):
            remote_type = "remote"
        ident = mapped.get("identifier")
        if ident is not None and not isinstance(ident, bool):
            if isinstance(ident, dict):
                ident_val = ident.get("value") or ident.get("name")
                source_job_id = str(ident_val) if ident_val not in (None, "") else None
            elif ident not in ("", None):
                source_job_id = str(ident)
    elif kind == "html":
        title = _str_or_empty(payload.get("title"))
        description = _strip_html(
            payload.get("description")
            or payload.get("content")
            or payload.get("jd_text")
            or ""
        )
        loc_val = payload.get("locations") or payload.get("location")
        if isinstance(loc_val, list):
            locations = [str(x).strip() for x in loc_val if str(x).strip()]
        elif isinstance(loc_val, str) and loc_val.strip():
            locations = [loc_val.strip()]
        url = _str_or_empty(
            payload.get("url")
            or payload.get("canonical_url")
            or payload.get("application_url")
        )
        sid = payload.get("id") or payload.get("source_job_id")
        source_job_id = str(sid) if sid not in (None, "") else None
        date_posted = _str_or_none(
            payload.get("date_posted") or payload.get("posted_at")
        )
    else:
        # Unknown kind: best-effort generic mapping, never guessed.
        title = _str_or_empty(payload.get("title") or raw.get("title"))
        description = _strip_html(
            payload.get("description") or raw.get("description") or ""
        )
        loc_val = payload.get("locations") or payload.get("location")
        if isinstance(loc_val, list):
            locations = [str(x).strip() for x in loc_val if str(x).strip()]
        elif isinstance(loc_val, str) and loc_val.strip():
            locations = [loc_val.strip()]
        url = _str_or_empty(
            payload.get("url") or payload.get("canonical_url") or raw.get("url") or ""
        )
        sid = payload.get("id") or payload.get("source_job_id")
        source_job_id = str(sid) if sid not in (None, "") else None
        date_posted = _str_or_none(payload.get("date_posted"))

    # Raw-level fallbacks that never guess: company/title/url only.
    if not company_name:
        company_name = _company_from_raw(raw, {})
    if not title:
        fallback_title = _str_or_empty(raw.get("title"))
        if fallback_title:
            title = fallback_title
    if not url:
        fallback_url = _str_or_empty(raw.get("url") or raw.get("canonical_url"))
        if fallback_url:
            url = fallback_url

    job["company_name"] = company_name
    job["title"] = title
    job["description"] = description
    job["locations"] = locations
    job["canonical_url"] = url
    job["application_url"] = url
    job["source_job_id"] = source_job_id
    job["date_posted"] = date_posted
    job["salary_min"] = salary_min
    job["salary_max"] = salary_max
    job["remote_type"] = remote_type
    # Generic salary passthrough when payload already carries it.
    if job["salary_min"] is None and isinstance(
        payload.get("salary_min"), (int, float)
    ):
        job["salary_min"] = payload.get("salary_min")
    if job["salary_max"] is None and isinstance(
        payload.get("salary_max"), (int, float)
    ):
        job["salary_max"] = payload.get("salary_max")
    if isinstance(payload.get("currency"), str) and payload.get("currency", "").strip():
        job["currency"] = payload["currency"].strip()
    # Company id passthrough (DB assigns id; origin may already know it).
    cid = raw.get("company_id") or payload.get("company_id")
    if isinstance(cid, str) and cid.strip():
        job["company_id"] = cid.strip()
    job["evidence"] = {
        "origin_kind": kind,
        "source_url": url,
    }

    # Confidence: completeness-based, deterministic.
    conf = 0.0
    if job["title"]:
        conf += 0.3
    if job["description"] and len(job["description"]) >= 50:
        conf += 0.3
    elif job["description"]:
        conf += 0.1
    if job["company_name"]:
        conf += 0.2
    if job["canonical_url"]:
        conf += 0.2
    job["confidence"] = round(min(1.0, conf), 3)

    provenance: dict[str, Any] = {}
    for key in FLAT_KEYS:
        val = job.get(key)
        is_default = val in (None, "", [], {})
        if key in ("currency", "status", "ats_type", "source", "extraction_version"):
            is_default = False
        provenance[key] = prov(
            val,
            kind or "unknown",
            url,
            method,
            0.0 if is_default else 0.9,
            False,
        )
    return {"job": job, "provenance": provenance}


def _longest_text(jobs: list[dict[str, Any]], field: str) -> Any:
    best: Any = ""
    best_len = -1
    for j in jobs:
        v = j.get(field) or ""
        if not isinstance(v, str):
            continue
        if len(v) > best_len:
            best = v
            best_len = len(v)
    return best


def _earliest_iso(jobs: list[dict[str, Any]], field: str) -> Optional[str]:
    best_raw: Optional[str] = None
    best_dt: Optional[datetime.datetime] = None
    for j in jobs:
        raw_val = j.get(field)
        if raw_val in (None, ""):
            continue
        dt = _parse_iso(raw_val)
        if dt is None:
            continue
        if best_dt is None or dt < best_dt:
            best_dt = dt
            best_raw = str(raw_val)
    if best_raw is not None:
        return best_raw
    # No parseable dates: first non-empty raw wins, else None.
    for j in jobs:
        if j.get(field) not in (None, ""):
            return j.get(field)  # type: ignore[no-any-return]
    return None


def _first_present(jobs: list[dict[str, Any]], field: str, default: Any) -> Any:
    for j in jobs:
        v = j.get(field)
        if v not in (None, ""):
            return v
    return default


def _first_non_none(jobs: list[dict[str, Any]], field: str) -> Any:
    for j in jobs:
        if j.get(field) is not None:
            return j.get(field)
    return None


def _union_locations(jobs: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for j in jobs:
        locs = j.get("locations")
        if isinstance(locs, str):
            locs = [locs] if locs.strip() else []
        if not isinstance(locs, list):
            continue
        for item in locs:
            s = str(item).strip()
            if s and s not in seen:
                seen.append(s)
    return seen


def _union_skills(jobs: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for j in jobs:
        skills = j.get("skills")
        if not isinstance(skills, list):
            continue
        for s in skills:
            t = str(s).strip()
            if t and t not in seen:
                seen.append(t)
    return seen


def merge_occurrences(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge secondary-source flats into one canonical flat.

    Rules: summed ``source_occurrences``, longest description-family text,
    earliest ``date_posted``, salary from whichever member has it, unioned
    locations/skills, per-field winners recorded in ``evidence``.
    """
    if not jobs:
        return _base_job()
    members = [dict(j) for j in jobs if isinstance(j, dict)]
    if not members:
        return _base_job()

    merged = _base_job()
    winners: dict[str, int] = {}

    def _track(field: str, idx: int) -> None:
        winners[field] = idx

    # Identifiers: first present wins.
    for field, default in (
        ("source", ""),
        ("ats_type", "unknown"),
        ("company_id", None),
        ("company_name", ""),
        ("title", ""),
        ("canonical_url", ""),
        ("application_url", ""),
        ("source_job_id", None),
        ("employment_type", ""),
        ("remote_type", ""),
        ("education", ""),
        ("currency", "USD"),
        ("status", "raw"),
        ("valid_through", None),
    ):
        found = default
        found_idx = 0
        for i, m in enumerate(members):
            v = m.get(field)
            if v not in (None, ""):
                found = v
                found_idx = i
                break
        merged[field] = found
        _track(field, found_idx)

    # Longest-text family.
    for field in (
        "description",
        "responsibilities",
        "requirements",
        "preferred_qualifications",
    ):
        best = ""
        best_idx = 0
        for i, m in enumerate(members):
            v = m.get(field) or ""
            if isinstance(v, str) and len(v) > len(best):
                best = v
                best_idx = i
        merged[field] = best
        _track(field, best_idx)

    # Earliest date_posted.
    earliest = _earliest_iso(members, "date_posted")
    merged["date_posted"] = earliest
    if earliest is not None:
        for i, m in enumerate(members):
            if m.get("date_posted") == earliest:
                _track("date_posted", i)
                break
    else:
        _track("date_posted", 0)

    # Salary: first non-None per sub-field wins.
    for field in ("salary", "salary_min", "salary_max"):
        val = None
        idx = 0
        for i, m in enumerate(members):
            if m.get(field) is not None:
                val = m.get(field)
                idx = i
                break
        merged[field] = val
        _track(field, idx)

    # Experience: first non-None wins.
    for field in ("experience_min", "experience_max"):
        merged[field] = _first_non_none(members, field)
        for i, m in enumerate(members):
            if m.get(field) is not None:
                _track(field, i)
                break
        else:
            _track(field, 0)

    merged["locations"] = _union_locations(members)
    _track("locations", 0)
    merged["skills"] = _union_skills(members)
    _track("skills", 0)

    # Occurrence count: union (sum).
    total = 0
    for m in members:
        try:
            total += int(m.get("source_occurrences", 1) or 1)
        except (TypeError, ValueError):
            total += 1
    merged["source_occurrences"] = max(1, total)
    _track("source_occurrences", 0)

    # Timestamps: earliest first_seen, latest last_seen/changed.
    first_seen: Optional[str] = None
    first_dt: Optional[datetime.datetime] = None
    for m in members:
        dt = _parse_iso(m.get("first_seen_at"))
        if dt is not None and (first_dt is None or dt < first_dt):
            first_dt = dt
            first_seen = m.get("first_seen_at")
    if first_seen is None:
        first_seen = _first_present(members, "first_seen_at", None)
    merged["first_seen_at"] = first_seen

    for ts_field in ("last_seen_at", "last_changed_at"):
        latest: Optional[str] = None
        latest_dt: Optional[datetime.datetime] = None
        for m in members:
            dt = _parse_iso(m.get(ts_field))
            if dt is not None and (latest_dt is None or dt > latest_dt):
                latest_dt = dt
                latest = m.get(ts_field)
        if latest is None:
            latest = _first_present(members, ts_field, None)
        merged[ts_field] = latest

    # Confidence: max; extraction_version: max; id stays None (DB assigns).
    try:
        merged["confidence"] = max(
            float(m.get("confidence", 0.0) or 0.0) for m in members
        )
    except (TypeError, ValueError):
        merged["confidence"] = 0.0
    try:
        merged["extraction_version"] = max(
            int(m.get("extraction_version", 1) or 1) for m in members
        )
    except (TypeError, ValueError):
        merged["extraction_version"] = 1
    merged["id"] = None

    # Evidence: merged sources + per-field winners (provenance note).
    sources = []
    for m in members:
        sources.append(
            {
                "source": m.get("source", ""),
                "source_job_id": m.get("source_job_id"),
                "ats_type": m.get("ats_type", "unknown"),
            }
        )
    base_evidence: dict[str, Any] = {}
    if isinstance(members[0].get("evidence"), dict):
        base_evidence = dict(members[0]["evidence"])
    base_evidence["merged_sources"] = sources
    base_evidence["merge_winners"] = winners
    base_evidence["merged_count"] = len(members)
    merged["evidence"] = base_evidence

    # Digest for content-hash style consumers.
    desc = merged.get("description") or ""
    merged["evidence"]["content_hash"] = hashlib.sha256(
        str(desc).encode("utf-8")
    ).hexdigest()[:32]
    return merged
