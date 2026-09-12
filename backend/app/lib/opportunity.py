"""P3: freshness, job quality, hiring momentum, opportunity score, morning brief.
Every number exposes its components — no black boxes (§21)."""

from __future__ import annotations

from datetime import datetime, timezone


def _parse_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def freshness(
    posted_at: str | None, verified_at: str | None = None, now: datetime | None = None
) -> dict:
    """§16: posted + verified timestamps -> score + HIGH/MED/LOW. Untrusted dates lower it."""
    now = now or datetime.now(timezone.utc)
    posted = _parse_dt(posted_at)
    verified = _parse_dt(verified_at)
    if not posted:
        return {"score": 0.3, "level": "LOW", "age_h": None, "trusted_date": False}
    age_h = max(0.0, (now - posted).total_seconds() / 3600)
    score = max(0.0, 1.0 - age_h / (7 * 24))
    level = "HIGH" if age_h <= 24 else "MED" if age_h <= 72 else "LOW"
    return {
        "score": round(score, 3),
        "level": level,
        "age_h": round(age_h, 1),
        "trusted_date": True,
        "verified_h_ago": round((now - verified).total_seconds() / 3600, 1)
        if verified
        else None,
    }


def job_quality(posting: dict, verification: str, fresh: dict) -> dict:
    """§17: source quality, verification, freshness, JD completeness, salary,
    employer confidence — explicitly NOT candidate fit."""
    parts = {
        "source": 1.0 if posting.get("ats_type", "unknown") != "unknown" else 0.5,
        "verification": {"VERIFIED": 1.0, "RECENTLY_VERIFIED": 0.8}.get(
            verification, 0.3
        ),
        "freshness": fresh.get("score", 0.0),
        "jd": min(1.0, len(posting.get("jd_text") or "") / 2000),
        "salary": 1.0
        if posting.get("salary_min") or posting.get("salary_max")
        else 0.0,
        "employer": 1.0
        if posting.get("employer_confidence", 1.0)
        and posting.get("employer") not in (None, "", "UNKNOWN")
        else 0.4,
    }
    score = round(100 * sum(parts.values()) / len(parts))
    return {"score": score, "parts": {k: round(v, 3) for k, v in parts.items()}}


def candidate_competitiveness(
    requirement_coverage: dict, seniority_ok: bool, evidence_strength: float
) -> dict:
    """§18: skill/experience/seniority/location/evidence/coverage — not keywords."""
    req = requirement_coverage or {}
    supported = req.get("supported", 0)
    total = max(1, req.get("total", 0))
    parts = {
        "skill": req.get("skill", 0.0),
        "experience": req.get("experience", 0.0),
        "seniority": 1.0 if seniority_ok else 0.3,
        "location": req.get("location", 0.0),
        "evidence": max(0.0, min(1.0, evidence_strength)),
        "coverage": supported / total,
    }
    score = round(100 * sum(parts.values()) / len(parts))
    return {"score": score, "parts": {k: round(v, 3) for k, v in parts.items()}}


def competition_level(signals: dict) -> dict:
    """§19: LOW/MEDIUM/HIGH/UNKNOWN + confidence. UNKNOWN is valid output (§36)."""
    if not signals.get("has_data", True):
        return {"level": "UNKNOWN", "confidence": 0.0, "why": ["insufficient evidence"]}
    points, why = 0, []
    if (signals.get("age_h") or 10**9) < 24:
        points -= 1
        why.append("fresh posting")
    if (signals.get("team_size") or 10**9) < 200:
        points -= 1
        why.append("small hiring team")
    if signals.get("duplicates", 0) >= 3:
        points += 1
        why.append("seen on 3+ sources")
    spec = signals.get("specificity")
    if spec is not None and spec < 0.3:
        points += 1
        why.append("broad requirements")
    level = "LOW" if points <= -1 else "HIGH" if points >= 1 else "MEDIUM"
    conf = 0.5 + 0.15 * len(why)
    return {"level": level, "confidence": round(min(0.95, conf), 2), "why": why}


def hiring_momentum(stats: dict) -> dict:
    """§20: company-level signal, never a promise."""
    score = min(
        1.0,
        (stats.get("added_7d", 0) / 10) * 0.5
        + (stats.get("eng_openings", 0) / 8) * 0.3
        + (1.0 if stats.get("added_24h", 0) > 0 else 0.0) * 0.2,
    )
    level = "HIGH" if score >= 0.6 else "MED" if score >= 0.3 else "LOW"
    return {"score": round(score, 3), "level": level}


def opportunity_score(
    fit: float, quality: float, fresh: float, competition: str, momentum: float
) -> dict:
    """§21: fit + quality + freshness + competition-advantage + momentum -> 0-100."""
    advantage = {"LOW": 1.0, "MEDIUM": 0.6, "HIGH": 0.25, "UNKNOWN": 0.5}[competition]
    parts = {
        "fit": fit / 100,
        "quality": quality / 100,
        "freshness": fresh,
        "advantage": advantage,
        "momentum": momentum,
    }
    weights = {
        "fit": 0.3,
        "quality": 0.2,
        "freshness": 0.15,
        "advantage": 0.25,
        "momentum": 0.1,
    }
    score = round(100 * sum(parts[k] * weights[k] for k in parts))
    return {
        "score": score,
        "parts": {k: round(v, 3) for k, v in parts.items()},
        "weights": weights,
    }


def decide(score: int, competition: str) -> str:
    """§22: APPLY / REVIEW / WATCH / SKIP triage."""
    if score >= 85 and competition == "LOW":
        return "APPLY"
    if score >= 65:
        return "REVIEW"
    if score >= 40:
        return "WATCH"
    return "SKIP"


def morning_brief(counts: dict, top: list[dict]) -> dict:
    """§27: the daily habit object. Counts in, top-3 out."""
    return {
        "checked": counts.get("checked", 0),
        "matched": counts.get("matched", 0),
        "strong": counts.get("strong", 0),
        "low_competition": counts.get("low_competition", 0),
        "high_opportunity": counts.get("high_opportunity", 0),
        "top": [
            {
                "title": t.get("title"),
                "company": t.get("company"),
                "opportunity": t.get("opportunity"),
                "competition": t.get("competition"),
                "posted": t.get("posted"),
                "why": t.get("why", [])[:4],
            }
            for t in top[:3]
        ],
    }
