"""Evidence mapping (§41) + verification-code extractor (§28) + resume health (§19)."""

from __future__ import annotations

import re

from .fabcheck import tokens


def map_evidence(tailored_bullets: list[str], source_resume: str) -> list[dict]:
    """Every tailored claim -> source lines supporting it. Pure + deterministic."""
    lines = [ln.strip() for ln in (source_resume or "").splitlines() if ln.strip()]
    line_tokens = [tokens(ln) for ln in lines]
    out = []
    for b in tailored_bullets or []:
        bt = tokens(b)
        hits = []
        for i, lt in enumerate(line_tokens):
            overlap = bt & lt
            if bt and len(overlap) / len(bt) >= 0.4:
                hits.append(
                    {
                        "line": i + 1,
                        "text": lines[i][:160],
                        "overlap": sorted(overlap)[:8],
                    }
                )
        hits.sort(key=lambda h: -len(h["overlap"]))
        out.append({"bullet": b, "verified": bool(hits), "evidence": hits[:2]})
    return out


CODE_RE = re.compile(r"\b(\d{4,8})\b")
LINK_RE = re.compile(
    r"https?://[^\s)>\"]*(?:verif|confirm|code|token|auth)[^\s)>\"]*", re.IGNORECASE
)


def extract_verification(subject: str, snippet: str) -> dict:
    """Detect verification codes/links in employer mail. Suggestion only."""
    text = f"{subject or ''}\n{snippet or ''}"
    codes = CODE_RE.findall(text)
    links = LINK_RE.findall(text)
    low = text.lower()
    wants = any(w in low for w in ("verif", "one-time", "otp", "confirm your", "code"))
    return {
        "required": bool(wants and (codes or links)),
        "codes": codes[:3],
        "links": links[:2],
    }


ACTION_VERBS = {
    "built",
    "led",
    "designed",
    "shipped",
    "launched",
    "improved",
    "reduced",
    "increased",
    "automated",
    "migrated",
    "scaled",
    "owned",
    "delivered",
    "created",
}
SECTIONS = {"experience", "education", "skills", "projects", "certifications"}


def resume_health(source: str) -> dict:
    """§19: usability of the resume FOR JobFlow systems — not human worth."""
    text = source or ""
    low = text.lower()
    found_sections = {s for s in SECTIONS if s in low}
    bullets = [ln for ln in text.splitlines() if ln.strip().startswith(("-", "•", "*"))]
    verbs = sum(1 for b in bullets if any(v in b.lower() for v in ACTION_VERBS))
    metrics = len(re.findall(r"\d+\s*(%|x|k|m|\+|years?|yrs?)", low))
    parts = {
        "skill_coverage": min(1.0, len(tokens(text)) / 120),
        "structure": len(found_sections) / len(SECTIONS),
        "ats_readability": 1.0 if len(text) < 20000 and "\t" not in text else 0.5,
        "experience_clarity": min(1.0, verbs / max(1, len(bullets)))
        if bullets
        else 0.3,
        "evidence_strength": min(1.0, metrics / 5),
    }
    score = round(100 * sum(parts.values()) / len(parts))
    missing = sorted(SECTIONS - found_sections)
    return {
        "score": score,
        "parts": {k: round(v * 100) for k, v in parts.items()},
        "missing_sections": missing,
        "bullets": len(bullets),
    }
