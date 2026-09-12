"""CHANGES slice: diffs, absent signals, salary-change text, freshness tiers.

Pure stdlib only. Python 3.9 compatible (no ``X | Y``).
"""

from __future__ import annotations

import datetime
from typing import Any, Optional


def _parse_dt(raw: Any) -> Optional[datetime.datetime]:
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


def _norm_locations(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    return [str(value).strip()]


def _salary_tuple(job: dict[str, Any]) -> tuple[Any, Any, Any, Any]:
    return (
        job.get("salary"),
        job.get("salary_min"),
        job.get("salary_max"),
        job.get("currency", "USD"),
    )


def _fmt_money(value: Any) -> str:
    if value is None or value == "":
        return "?"
    return str(value)


def format_salary_change(
    old: dict[str, Any], new: dict[str, Any], currency: str = "USD"
) -> str:
    """Human-readable per-field salary-change text from two flats."""
    old = old if isinstance(old, dict) else {}
    new = new if isinstance(new, dict) else {}
    cur = str(new.get("currency") or old.get("currency") or currency)
    o_min, o_max = old.get("salary_min"), old.get("salary_max")
    n_min, n_max = new.get("salary_min"), new.get("salary_max")
    o_sal, n_sal = old.get("salary"), new.get("salary")

    o_empty = o_min is None and o_max is None and o_sal is None
    n_empty = n_min is None and n_max is None and n_sal is None
    if o_empty and n_empty:
        return f"No salary info ({cur})"
    if o_empty and not n_empty:
        if n_min is not None or n_max is not None:
            return f"Salary added: {_fmt_money(n_min)}-{_fmt_money(n_max)} {cur}"
        return f"Salary added: {_fmt_money(n_sal)} {cur}"
    if not o_empty and n_empty:
        if o_min is not None or o_max is not None:
            return f"Salary removed (was {_fmt_money(o_min)}-{_fmt_money(o_max)} {cur})"
        return f"Salary removed (was {_fmt_money(o_sal)} {cur})"
    if (o_min, o_max, o_sal) == (n_min, n_max, n_sal):
        if n_min is not None or n_max is not None:
            return f"Salary unchanged: {_fmt_money(n_min)}-{_fmt_money(n_max)} {cur}"
        return f"Salary unchanged: {_fmt_money(n_sal)} {cur}"
    if o_min is not None or o_max is not None or n_min is not None or n_max is not None:
        old_cur = str(old.get("currency") or cur)
        return (
            f"Salary changed from {_fmt_money(o_min)}-{_fmt_money(o_max)} "
            f"{old_cur} to {_fmt_money(n_min)}-{_fmt_money(n_max)} {cur}"
        )
    old_cur = str(old.get("currency") or cur)
    return f"Salary changed from {_fmt_money(o_sal)} {old_cur} to {_fmt_money(n_sal)} {cur}"


# Alias for integrators that expect the longer name.
salary_change_text = format_salary_change


def diff_jobs(old: Optional[dict[str, Any]], new: dict[str, Any]) -> dict[str, Any]:
    """Compare flats on title/description/requirements/salary/location/url.

    Returns ``{"changed": bool, "fields": {field: (old, new)}, "events": [...]}``.
    ``old=None`` means creation -> ``JOB_CREATED``.
    """
    new = new if isinstance(new, dict) else {}
    if old is None:
        return {
            "changed": True,
            "fields": {},
            "events": [{"type": "JOB_CREATED", "fields": []}],
        }
    if not isinstance(old, dict):
        return {
            "changed": True,
            "fields": {},
            "events": [{"type": "JOB_CREATED", "fields": []}],
        }

    fields: dict[str, Any] = {}

    if (old.get("title") or "") != (new.get("title") or ""):
        fields["title"] = (old.get("title"), new.get("title"))
    if (old.get("description") or "") != (new.get("description") or ""):
        fields["description"] = (old.get("description"), new.get("description"))
    if (old.get("requirements") or "") != (new.get("requirements") or ""):
        fields["requirements"] = (old.get("requirements"), new.get("requirements"))

    old_sal = _salary_tuple(old)
    new_sal = _salary_tuple(new)
    if old_sal != new_sal:
        fields["salary"] = (old_sal, new_sal)

    old_loc = _norm_locations(old.get("locations", old.get("location")))
    new_loc = _norm_locations(new.get("locations", new.get("location")))
    if old_loc != new_loc:
        fields["location"] = (old_loc, new_loc)

    if (old.get("application_url") or "") != (new.get("application_url") or ""):
        fields["application_url"] = (
            old.get("application_url"),
            new.get("application_url"),
        )

    if not fields:
        return {"changed": False, "fields": {}, "events": []}

    changed_names = sorted(fields.keys())
    event: dict[str, Any] = {
        "type": "JOB_UPDATED",
        "fields": changed_names,
    }
    if "salary" in fields:
        event["salary_change"] = format_salary_change(old, new)
        event["detail"] = event["salary_change"]
    else:
        event["detail"] = f"Updated: {', '.join(changed_names)}"
    return {"changed": True, "fields": fields, "events": [event]}


def absent_signal(seen_before: bool, seen_now: bool) -> Optional[dict[str, Any]]:
    """Map presence transitions to JOB_CLOSED / JOB_REOPENED events.

    Returns an event dict or ``None`` when there is no transition.
    """
    before = bool(seen_before)
    now = bool(seen_now)
    if before and not now:
        return {"type": "JOB_CLOSED"}
    if not before and now:
        return {"type": "JOB_REOPENED"}
    return None


def freshness_priority(job: dict[str, Any], now_iso: str) -> dict[str, Any]:
    """Score recency from posted/first_seen/changed dates.

    ``<24h`` -> hot, ``<7d`` -> warm, else cold. Unknown dates -> cold,
    never hot. Score is ``0..1`` via ``1 - age_h / (7*24)``.
    """
    job = job if isinstance(job, dict) else {}
    now = _parse_dt(now_iso)
    if now is None:
        try:
            now = datetime.datetime.now(datetime.timezone.utc)
        except (ValueError, TypeError):
            return {"score": 0.0, "tier": "cold"}

    candidates = []
    for field in ("date_posted", "first_seen_at", "last_changed_at"):
        dt = _parse_dt(job.get(field))
        if dt is not None:
            candidates.append(dt)
    if not candidates:
        return {"score": 0.0, "tier": "cold"}

    most_recent = max(candidates)
    age_h = max(0.0, (now - most_recent).total_seconds() / 3600)
    score = max(0.0, 1.0 - age_h / (7 * 24))
    score = round(min(1.0, score), 3)
    if age_h < 24:
        tier = "hot"
    elif age_h < 7 * 24:
        tier = "warm"
    else:
        tier = "cold"
    return {"score": score, "tier": tier}
