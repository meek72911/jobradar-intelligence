"""Lane B: competition-weight calibration hook. Weights backtest against outcomes;
defaults are the PRD heuristic until real data arrives."""

from __future__ import annotations

DEFAULT_WEIGHTS = {"age": 0.6, "size": 0.4}


def calibrated_score(
    team_size: int | None, age_days: int, weights: dict | None = None
) -> float:
    w = weights or DEFAULT_WEIGHTS
    size_term = 0.0 if (team_size or 9999) < 200 else 1.0
    age_term = min(age_days / 7.0, 1.0)
    return round(w["age"] * age_term + w["size"] * size_term, 3)


def backtest_weights(cases: list[dict]) -> dict:
    """cases: [{team_size, age_days, interviewed: bool}]. Picks the age/size split
    maximizing (interviewed & low-score) separation. Pure + tiny — rerun as data grows."""
    if not cases:
        return dict(DEFAULT_WEIGHTS)
    best, best_sep = dict(DEFAULT_WEIGHTS), -1.0
    for age_w in (0.4, 0.5, 0.6, 0.7, 0.8):
        w = {"age": age_w, "size": round(1 - age_w, 2)}
        pos = [
            calibrated_score(c.get("team_size"), c.get("age_days", 0), w)
            for c in cases
            if c.get("interviewed")
        ]
        neg = [
            calibrated_score(c.get("team_size"), c.get("age_days", 0), w)
            for c in cases
            if not c.get("interviewed")
        ]
        if not pos or not neg:
            continue
        sep = (sum(neg) / len(neg)) - (sum(pos) / len(pos))
        if sep > best_sep:
            best, best_sep = w, sep
    return best
