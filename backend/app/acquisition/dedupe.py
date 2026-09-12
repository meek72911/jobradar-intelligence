"""DEDUPE slice: group duplicates, merge groups, plan pure DB inserts.

Pure stdlib only (hashlib for fuzzy keys). No supabase calls here.
Python 3.9 compatible (no ``X | Y``).
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Callable, Optional

try:
    from .normalize import merge_occurrences
except ImportError:  # pragma: no cover - package-layout fallback
    from app.acquisition.normalize import merge_occurrences  # type: ignore[no-redef]

WS_RE = re.compile(r"\s+")


def _norm(value: Any) -> str:
    return WS_RE.sub(" ", str(value or "").lower().strip())


def _location_str(job: dict[str, Any]) -> str:
    locs = job.get("locations", job.get("location", ""))
    if isinstance(locs, list):
        return ", ".join(str(x) for x in locs)
    return str(locs or "")


def _employer_str(job: dict[str, Any]) -> str:
    for k in ("company_name", "company", "employer"):
        v = job.get(k)
        if isinstance(v, str) and v.strip():
            return v
        if isinstance(v, dict) and isinstance(v.get("name"), str):
            return v["name"]
    cid = job.get("company_id")
    if isinstance(cid, str) and cid.strip():
        return cid
    return ""


def _content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:32]


def dedupe_key(job: dict[str, Any]) -> str:
    """Exact ``ats:source_job_id`` when present, else fuzzy employer+title+loc."""
    sid = job.get("source_job_id", job.get("ats_job_id", job.get("requisition_id")))
    if sid not in (None, "") and not isinstance(sid, bool):
        ats = job.get("ats_type") or job.get("source") or "?"
        ats_s = str(ats).strip() or "?"
        return f"{ats_s}:{str(sid).strip()}"
    fuzzy = "|".join(
        [
            _norm(_employer_str(job)),
            _norm(job.get("title")),
            _norm(_location_str(job)),
        ]
    )
    return "fuzzy:" + _content_hash(fuzzy)


def group_duplicates(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group flats by dedupe key -> ``[{key, members}]`` (order-stable)."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    order: list[str] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        key = dedupe_key(job)
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(job)
    return [{"key": k, "members": buckets[k]} for k in order]


def merge_group(members: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge one duplicate group into a canonical flat (reuses normalize)."""
    return merge_occurrences(list(members or []))


def _is_exact_key(key: str) -> bool:
    return not str(key or "").startswith("fuzzy:")


def _primary_index(members: list[dict[str, Any]]) -> int:
    best_idx = 0
    best_len = -1
    for i, m in enumerate(members):
        desc = m.get("description") or ""
        if not isinstance(desc, str):
            desc = str(desc)
        if len(desc) > best_len:
            best_len = len(desc)
            best_idx = i
    return best_idx


def plan_inserts(
    groups: list[dict[str, Any]],
    sb: Any = None,
    company_lookup: Optional[Callable[[str], Optional[str]]] = None,
) -> dict[str, Any]:
    """Plan posting + posting_sources rows without touching supabase.

    ``groups`` is ``[{key, members}]`` from :func:`group_duplicates`.
    ``sb`` is accepted for integrator compatibility but never used (pure).
    ``company_lookup`` is ``callable(name) -> id | None``; ``None`` keeps
    the merged ``company_id`` as-is. A positional callable in ``sb`` is
    treated as the lookup for ergonomics.
    """
    # Ergonomics: plan_inserts(groups, lookup_fn) still works.
    if callable(sb) and company_lookup is None:
        company_lookup = sb
        sb = None

    inserts: list[dict[str, Any]] = []
    occurrences: list[dict[str, Any]] = []
    for group in groups or []:
        if not isinstance(group, dict):
            continue
        key = str(group.get("key") or "")
        members = group.get("members") or []
        if not isinstance(members, list) or not members:
            continue
        canonical = merge_group(members)
        if callable(company_lookup):
            try:
                resolved = company_lookup(str(canonical.get("company_name") or ""))
            except (TypeError, ValueError):
                resolved = None
            if resolved not in (None, ""):
                canonical["company_id"] = resolved
        inserts.append(canonical)

        exact = _is_exact_key(key)
        dup_conf = 1.0 if exact else 0.7
        primary = _primary_index(members)
        for i, m in enumerate(members):
            if not isinstance(m, dict):
                continue
            occurrences.append(
                {
                    "group_key": key,
                    "source": m.get("source", ""),
                    "source_job_id": m.get("source_job_id", m.get("ats_job_id")),
                    "ats_type": m.get("ats_type", "unknown"),
                    "canonical_url": m.get("canonical_url", ""),
                    "application_url": m.get("application_url", ""),
                    "company_name": m.get("company_name", ""),
                    "title": m.get("title", ""),
                    "is_primary": bool(i == primary),
                    "dup_confidence": dup_conf,
                }
            )
    return {"insert": inserts, "occurrences": occurrences}
