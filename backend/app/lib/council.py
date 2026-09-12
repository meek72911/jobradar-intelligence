"""P4: selective LLM council (OliWoods pattern, adapted). Rule-based advisors today
($0, deterministic); LLM upgrade plugs in behind the same interface + budget.
Flow: complexity router -> independent votes -> blind peer review -> chairman."""

from __future__ import annotations

ADVISORS = [
    "source_scout",
    "verifier",
    "job_intel",
    "competition",
    "candidate_match",
    "opportunity",
]
CONSERVATIVE = ["SKIP", "WATCH", "REVIEW", "APPLY"]  # ties resolve toward caution

TRIGGER_FLAGS = [
    "ambiguous_employer",
    "agency",
    "duplicate",
    "quality_uncertain",
    "competition_uncertain",
    "unusual_jd",
    "fit_ambiguous",
    "high_value",
]


def complexity(evidence: dict) -> int:
    """§30: 1-3 rules/single, 4-6 fast council, 7-10 full council."""
    score = 2.0
    for f in TRIGGER_FLAGS:
        if evidence.get(f):
            score += 1.1
    return max(1, min(10, round(score)))


def route(complexity_score: int) -> str:
    if complexity_score <= 3:
        return "rules"
    if complexity_score <= 6:
        return "fast"
    return "full"


def _vote(decision: str, confidence: float, reasoning: str) -> dict:
    return {"decision": decision, "confidence": confidence, "reasoning": reasoning}


def advise(advisor: str, ev: dict) -> dict:
    """Independent advisor vote from shared evidence (§32). Pure + deterministic."""
    if advisor == "source_scout":
        conf = ev.get("source_confidence", 0.5)
        if conf < 0.4:
            return _vote(
                "WATCH", 0.7, f"source confidence {conf}: observe, don't commit"
            )
        return _vote("REVIEW", 0.6, f"source confidence {conf}: proceed to review")
    if advisor == "verifier":
        if ev.get("expired"):
            return _vote("SKIP", 0.95, "posting expired")
        if ev.get("employer") in (None, "", "UNKNOWN"):
            return _vote("REVIEW", 0.6, "employer unverified — human should confirm")
        if ev.get("verification") == "STALE":
            return _vote("WATCH", 0.6, "stale verification — re-check before effort")
        return _vote("APPLY", 0.75, "verified active posting")
    if advisor == "job_intel":
        if (ev.get("jd_words") or 0) < 100:
            return _vote("REVIEW", 0.6, "thin JD — quality uncertain")
        return _vote("APPLY", 0.7, "complete JD with requirements")
    if advisor == "competition":
        level = ev.get("competition", "UNKNOWN")
        if level == "HIGH":
            return _vote("WATCH", 0.7, "crowded — effort better spent elsewhere")
        if level == "UNKNOWN":
            return _vote("REVIEW", 0.5, "competition unknown — don't assume")
        return _vote("APPLY", 0.7, f"competition {level}")
    if advisor == "candidate_match":
        fit = ev.get("fit", 0)
        if fit >= 85:
            return _vote("APPLY", 0.8, f"fit {fit}")
        if fit >= 60:
            return _vote("REVIEW", 0.6, f"fit {fit} — check gaps")
        if fit >= 40:
            return _vote("WATCH", 0.5, f"fit {fit} — marginal")
        return _vote("SKIP", 0.8, f"fit {fit} — poor use of time")
    if advisor == "opportunity":
        score = ev.get("opportunity", 0)
        if score >= 85:
            return _vote("APPLY", 0.8, f"opportunity {score}")
        if score >= 65:
            return _vote("REVIEW", 0.6, f"opportunity {score}")
        if score >= 40:
            return _vote("WATCH", 0.5, f"opportunity {score}")
        return _vote("SKIP", 0.8, f"opportunity {score}")
    raise ValueError(f"unknown advisor {advisor}")


def blind_review(reviewer: str, votes: dict[str, dict]) -> dict:
    """§33: anonymized peer review against a rubric. No copying — scores only."""
    scores = {}
    for advisor, v in votes.items():
        if advisor == reviewer:
            continue
        s = {
            "correctness": 0.8
            if v["decision"] in ("APPLY", "REVIEW", "WATCH", "SKIP")
            else 0.0,
            "evidence": 0.9 if len(v.get("reasoning", "")) > 10 else 0.4,
            "completeness": 0.7,
            "uncertainty": v.get("confidence", 0.5),
            "competition_reasoning": 0.8
            if "competition" in v.get("reasoning", "").lower()
            or advisor == "competition"
            else 0.5,
        }
        scores[advisor] = s
    return {"reviewer": reviewer, "scores": scores}


def chairman(evidence: dict, votes: dict[str, dict], reviews: list[dict]) -> dict:
    """§34: agreement, clashes, blind spots, recommendation, confidence, dissent, first step."""
    from collections import Counter

    counts = Counter(v["decision"] for v in votes.values())
    top = counts.most_common()
    winners = [d for d, n in top if n == top[0][1]]
    # ties resolve toward caution
    recommendation = sorted(winners, key=CONSERVATIVE.index)[0]
    confidence = round(
        sum(v.get("confidence", 0.5) for v in votes.values()) / max(1, len(votes)), 2
    )
    dissent = [
        {"advisor": a, "decision": v["decision"], "dissent_reason": v["reasoning"]}
        for a, v in votes.items()
        if v["decision"] != recommendation
    ]
    agree = [d for d, n in top if n > 1]
    clashes = [
        f"{a}: {v['decision']}"
        for a, v in votes.items()
        if v["decision"] != recommendation
    ]
    blind = []
    if evidence.get("competition") == "UNKNOWN":
        blind.append("competition evidence missing — estimate, don't assume")
    if not evidence.get("salary_known"):
        blind.append("no salary signal")
    # Safety caps (verification can only downgrade, never upgrade).
    cap, cap_why = "APPLY", ""
    if evidence.get("expired"):
        cap, cap_why = "SKIP", "posting expired"
    elif (evidence.get("fit") or 100) < 40 or (evidence.get("opportunity") or 100) < 35:
        cap, cap_why = "SKIP", "poor-fit floor: effort would be wasted"
    elif evidence.get("duplicate"):
        cap, cap_why = "WATCH", "possible duplicate of tracked job"
    elif evidence.get("agency"):
        cap, cap_why = "REVIEW", "agency relationship unconfirmed"
    elif evidence.get("employer") in (None, "", "UNKNOWN"):
        cap, cap_why = "REVIEW", "employer unverified"
    elif evidence.get("verification") == "STALE" and recommendation == "APPLY":
        cap, cap_why = "WATCH", "stale verification"
    if CONSERVATIVE.index(cap) < CONSERVATIVE.index(recommendation):
        clashes.append(f"safety cap: {recommendation} -> {cap} ({cap_why})")
        recommendation = cap
    first = {
        "APPLY": "Open the application package for approval.",
        "REVIEW": "Read the tailored diff and intended answers.",
        "WATCH": "Set a re-check; do not spend effort yet.",
        "SKIP": "Record the skip reason and move on.",
    }[recommendation]
    return {
        "agreement": f"{top[0][1]}/{len(votes)} → {', '.join(agree) or recommendation}",
        "clashes": "; ".join(clashes),
        "blind_spots": "; ".join(blind),
        "recommendation": recommendation,
        "confidence": confidence,
        "dissent": dissent,
        "first_step": first,
    }


class Budget:
    """§61: cache + governor. Full councils are budgeted; obvious cases cost $0."""

    def __init__(self, full_per_day: int = 25):
        self.full_per_day = full_per_day
        self.used_full = 0
        self.cache: dict[str, dict] = {}

    def verdict(self, evidence: dict, evidence_key: str) -> dict:
        if evidence_key in self.cache:
            return {**self.cache[evidence_key], "cached": True}
        score = complexity(evidence)
        mode = route(score)
        if mode == "rules":
            votes = {a: advise(a, evidence) for a in ("candidate_match", "opportunity")}
            out = {
                "mode": mode,
                "verdict": chairman(evidence, votes, []),
                "cached": False,
            }
        else:
            if mode == "full":
                if self.used_full >= self.full_per_day:
                    mode = "fast"
                else:
                    self.used_full += 1
            advisors = ADVISORS if mode == "full" else ADVISORS[:4]
            votes = {a: advise(a, evidence) for a in advisors}
            reviews = [blind_review(a, votes) for a in advisors]
            out = {
                "mode": mode,
                "verdict": chairman(evidence, votes, reviews),
                "cached": False,
            }
        self.cache[evidence_key] = out
        return out
