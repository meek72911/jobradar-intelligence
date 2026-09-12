"""VERIFY slice: flat Job -> verdict + per-field checks + confidence.

Pure stdlib only. Never raises on odd shapes; unknowns are handled.
Python 3.9 compatible (no ``X | Y``).
"""

from __future__ import annotations

import datetime
import re
from typing import Any, Optional
from urllib.parse import urlparse

JOB_KEYWORD_RE = re.compile(
    r"role|responsibilit|qualific|experience|apply|salary|benefits",
    re.IGNORECASE,
)

KNOWN_EMPLOYMENT = {
    "full-time",
    "full_time",
    "fulltime",
    "part-time",
    "part_time",
    "parttime",
    "contract",
    "contractor",
    "temporary",
    "permanent",
    "internship",
    "apprenticeship",
    "freelance",
}

KNOWN_REMOTE = {
    "remote",
    "hybrid",
    "on-site",
    "onsite",
    "on_site",
    "in-office",
    "in_office",
    "inoffice",
    "flexible",
}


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


def _check(checks: list[dict[str, Any]], field: str, ok: bool, reason: str) -> None:
    checks.append({"field": field, "ok": bool(ok), "reason": reason})


def _norm_vocab(value: Any) -> str:
    return str(value or "").strip().lower().replace("_", "-").replace(" ", "-")


def verify_job(job: dict[str, Any]) -> dict[str, Any]:
    """Validate a flat job.

    Returns ``{"verdict": ..., "checks": [...], "confidence": float}`` where
    verdict is one of ``VALID`` | ``PARTIALLY_VALID`` | ``UNCERTAIN`` | ``INVALID``.
    """
    job = job if isinstance(job, dict) else {}
    checks: list[dict[str, Any]] = []

    # Title non-empty.
    title = job.get("title")
    if isinstance(title, str) and title.strip():
        _check(checks, "title", True, "title present")
    else:
        _check(checks, "title", False, "title missing or empty")

    # Company present (name or id).
    company_name = job.get("company_name")
    company_id = job.get("company_id")
    company_alt = job.get("company", job.get("employer"))
    if (
        (isinstance(company_name, str) and company_name.strip())
        or (isinstance(company_alt, str) and company_alt.strip())
        or (company_id not in (None, ""))
    ):
        _check(checks, "company", True, "company present")
    else:
        _check(checks, "company", False, "company missing")

    # Canonical URL parses (scheme + host). Fall back to application_url.
    url = job.get("canonical_url") or job.get("application_url") or ""
    try:
        parsed = urlparse(str(url).strip())
        if parsed.scheme in ("http", "https") and parsed.netloc:
            _check(checks, "canonical_url", True, "url parses")
        else:
            _check(checks, "canonical_url", False, "url missing scheme or host")
    except (ValueError, TypeError, AttributeError):
        _check(checks, "canonical_url", False, "url unparseable")

    # Description length >= 50.
    description = job.get("description") or ""
    if not isinstance(description, str):
        description = str(description)
    if len(description) >= 50:
        _check(checks, "description_length", True, "description length ok")
    else:
        _check(
            checks,
            "description_length",
            False,
            f"description too short ({len(description)} chars)",
        )

    # Job-like keywords present, else INVALID "not job-related".
    if JOB_KEYWORD_RE.search(description):
        _check(checks, "description_keywords", True, "job-related keywords found")
    else:
        _check(checks, "description_keywords", False, "not job-related")

    # Location structure (string or list).
    loc: Any = None
    if "locations" in job:
        loc = job.get("locations")
    elif "location" in job:
        loc = job.get("location")
    else:
        loc = []
    if loc in (None, "", []):
        _check(checks, "location", True, "no location (unknown)")
    elif isinstance(loc, str):
        _check(checks, "location", True, "location string ok")
    elif isinstance(loc, list):
        if all(isinstance(x, str) for x in loc):
            _check(checks, "location", True, "location list ok")
        else:
            _check(checks, "location", False, "location list has non-string")
    else:
        _check(checks, "location", False, "location must be string or list")

    # Salary pair sane (min <= max when both present).
    smin = job.get("salary_min")
    smax = job.get("salary_max")
    if smin is None or smax is None or smin == "" or smax == "":
        _check(checks, "salary", True, "salary absent or partial (ok)")
    else:
        try:
            fmin = float(smin)  # type: ignore[arg-type]
            fmax = float(smax)  # type: ignore[arg-type]
            if fmin <= fmax:
                _check(checks, "salary", True, "salary range sane")
            else:
                _check(checks, "salary", False, "salary min > max")
        except (TypeError, ValueError):
            _check(checks, "salary", False, "salary values not numeric")

    # Dates ISO-parseable when present.
    date_bad = False
    date_reasons = []
    for field in ("date_posted", "valid_through"):
        val = job.get(field)
        if val in (None, ""):
            continue
        if _parse_iso(val) is None:
            date_bad = True
            date_reasons.append(f"{field} not ISO-parseable")
    if date_bad:
        _check(checks, "date_posted", False, "; ".join(date_reasons))
    else:
        _check(checks, "date_posted", True, "dates ok or absent")

    # Employment / remote vocab within known sets else UNCERTAIN.
    vocab_bad = False
    emp = job.get("employment_type") or ""
    if isinstance(emp, str) and emp.strip():
        if _norm_vocab(emp) not in KNOWN_EMPLOYMENT:
            _check(checks, "employment_type", False, "unknown employment_type vocab")
            vocab_bad = True
        else:
            _check(checks, "employment_type", True, "employment_type known")
    else:
        _check(checks, "employment_type", True, "employment_type absent (unknown)")

    rem = job.get("remote_type") or ""
    if isinstance(rem, str) and rem.strip():
        if _norm_vocab(rem) not in KNOWN_REMOTE:
            _check(checks, "remote_type", False, "unknown remote_type vocab")
            vocab_bad = True
        else:
            _check(checks, "remote_type", True, "remote_type known")
    else:
        _check(checks, "remote_type", True, "remote_type absent (unknown)")

    # Corruption markers -> INVALID.
    corrupt_reason = ""
    title_text = title if isinstance(title, str) else ""
    desc_text = description
    if "\ufffd" in title_text or "\ufffd" in desc_text or "�" in desc_text:
        corrupt_reason = "replacement-char corruption marker"
    elif "access denied" in title_text.lower():
        corrupt_reason = "access denied in title"
    elif "404" in title_text:
        corrupt_reason = "404 in title"
    if corrupt_reason:
        _check(checks, "corruption", False, corrupt_reason)
    else:
        _check(checks, "corruption", True, "no corruption markers")

    # Verdict hierarchy: INVALID > UNCERTAIN > PARTIALLY_VALID > VALID.
    by_field = {c["field"]: c for c in checks}
    invalid = False
    if not by_field.get("corruption", {}).get("ok", True):
        invalid = True
    if not by_field.get("description_keywords", {}).get("ok", True):
        invalid = True

    if invalid:
        verdict = "INVALID"
    elif vocab_bad:
        verdict = "UNCERTAIN"
    elif all(c["ok"] for c in checks):
        verdict = "VALID"
    else:
        verdict = "PARTIALLY_VALID"

    total = len(checks) if checks else 1
    ok_count = sum(1 for c in checks if c["ok"])
    confidence = round(ok_count / total, 3)
    return {"verdict": verdict, "checks": checks, "confidence": confidence}
