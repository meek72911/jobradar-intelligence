"""Meaningful-change detection: strip volatile text (timestamps, counters, cookie/banner text, scripts) then hash."""
from __future__ import annotations
import hashlib
import re

_VOLATILE = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:?\d{2})?)?\b"),
    re.compile(r"\b\d{1,2}[:.]\d{2}(:\d{2})?\s?(am|pm)?\b", re.I),
    re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2},? \d{4}\b", re.I),
    re.compile(r"(©|copyright)\s*\d{4}", re.I),
    re.compile(r"\b\d+\s+(views?|visitors?|online|users? online)\b", re.I),
    re.compile(r"\b[0-9a-f]{16,}\b", re.I),             # nonces / build hashes
]
_BANNER = re.compile(r"(we use cookies|accept (all )?cookies|cookie (policy|settings)|subscribe to our newsletter|sponsored|advertisement)", re.I)


def filtered_text(text: str) -> str:
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or _BANNER.search(ln):
            continue
        for rx in _VOLATILE:
            ln = rx.sub(" ", ln)
        ln = " ".join(ln.lower().split())
        if ln:
            out.append(ln)
    return "\n".join(out)


def sha(s: str | bytes) -> str:
    if isinstance(s, str):
        s = s.encode()
    return hashlib.blake2b(s, digest_size=16).hexdigest()


def classify_change(old_filtered: str, new_filtered: str, jobs_old: set, jobs_new: set) -> str:
    if old_filtered == new_filtered:
        return "cosmetic"
    if jobs_old != jobs_new:
        return "jobs_changed"
    return "content_changed"


def next_interval(cur: float, changed: bool, min_s: float, max_s: float) -> float:
    """Adaptive revisit: shrink on change, grow on no-change, within site limits."""
    return max(min_s, cur * 0.5) if changed else min(max_s, cur * 1.6)
