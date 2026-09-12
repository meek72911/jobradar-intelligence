"""Lane B: fabrication checker — zero tolerance. Every tailored bullet must trace
to the source resume by token overlap. Pure, deterministic, no LLM."""

from __future__ import annotations

import re

_WORD = re.compile(r"[a-z0-9]+")
STOP = frozenset(
    [
        "and",
        "the",
        "for",
        "with",
        "our",
        "you",
        "your",
        "are",
        "was",
        "were",
        "has",
        "have",
        "had",
        "this",
        "that",
        "from",
        "into",
        "over",
        "such",
        "than",
        "then",
        "them",
        "they",
        "their",
        "its",
        "our",
        "will",
        "would",
        "could",
        "should",
        "may",
        "also",
        "per",
        "role",
        "job",
        "team",
        "work",
        "experience",
        "years",
        "skills",
        "including",
        "plus",
    ]
)


def tokens(text: str) -> set[str]:
    return {
        w for w in _WORD.findall((text or "").lower()) if w not in STOP and len(w) > 2
    }


def bullet_supported(
    bullet: str, source_tokens: set[str], threshold: float = 0.5
) -> bool:
    """A bullet is supported if >=threshold of its content tokens appear in the source."""
    bt = tokens(bullet)
    if not bt:
        return True
    return len(bt & source_tokens) / len(bt) >= threshold


def check_tailored(tailored: dict, source_resume: str, threshold: float = 0.5) -> dict:
    """Returns {ok, unsupported:[...]}. ok=False blocks the diff from reaching review."""
    st = tokens(source_resume)
    bad = [
        b
        for b in (tailored.get("bullets") or [])
        if isinstance(b, str) and not bullet_supported(b, st, threshold)
    ]
    summary = tailored.get("summary") or ""
    if (
        isinstance(summary, str)
        and summary
        and not bullet_supported(summary, st, threshold)
    ):
        bad.append(f"summary: {summary[:120]}")
    return {"ok": not bad, "unsupported": bad}
