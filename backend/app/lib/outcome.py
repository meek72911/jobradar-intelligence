"""P5: outcome learning (§38-39, §47). Only REAL observed outcomes — never priors.
Source effectiveness: which sources produce interviews. Personal ranking: which
role types, sizes, sources, signals work best for THIS candidate."""

from __future__ import annotations

from collections import defaultdict


def source_effectiveness(applications: list[dict]) -> list[dict]:
    """Per-source funnel: matched -> approved -> applied -> interview -> offer.
    Each app row: {source, approved, applied, interview, offer} booleans."""
    agg: dict[str, dict] = defaultdict(
        lambda: {
            "matched": 0,
            "approved": 0,
            "applied": 0,
            "interviews": 0,
            "offers": 0,
        }
    )
    for a in applications:
        s = agg[a.get("source") or "unknown"]
        s["matched"] += 1
        for k in ("approved", "applied"):
            if a.get(k):
                s[k] += 1
        if a.get("interview"):
            s["interviews"] += 1
        if a.get("offer"):
            s["offers"] += 1
    out = []
    for source, s in agg.items():
        rate = s["interviews"] / s["applied"] if s["applied"] else 0.0
        out.append({"source": source, **s, "interview_rate": round(rate, 3)})
    return sorted(out, key=lambda r: (-r["interview_rate"], -r["applied"]))


def personal_ranking(outcomes: list[dict]) -> dict:
    """§47 MY JOB SEARCH: best role type / company size / source / signal.
    Each outcome: {dimension:value..., interview: bool} e.g.
    {"role": "Full-stack", "size": "20-200", "source": "startup", "signal": "fresh",
     "interview": True}. Dimensions with <3 samples are reported, never ranked."""
    dims = ("role", "size", "source", "signal")
    stats: dict[str, dict[str, dict]] = {
        d: defaultdict(lambda: {"n": 0, "hits": 0}) for d in dims
    }
    totals = {"n": 0, "hits": 0}
    for o in outcomes:
        totals["n"] += 1
        totals["hits"] += 1 if o.get("interview") else 0
        for d in dims:
            if o.get(d):
                stats[d][o[d]]["n"] += 1
                stats[d][o[d]]["hits"] += 1 if o.get("interview") else 0
    ranking = {}
    for d in dims:
        ranked = sorted(
            (
                {"value": v, "n": s["n"], "rate": round(s["hits"] / s["n"], 3)}
                for v, s in stats[d].items()
                if s["n"] >= 3
            ),
            key=lambda r: -r["rate"],
        )
        ranking[d] = ranked
    base = totals["hits"] / totals["n"] if totals["n"] else 0.0
    return {
        "applications": totals["n"],
        "interviews": totals["hits"],
        "response_rate": round(base, 3),
        "best": {d: (ranking[d][0] if ranking[d] else None) for d in dims},
        "all": ranking,
    }
