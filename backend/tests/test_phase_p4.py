"""P4 tests: router, advisors, blind review, chairman, budget, golden evals."""

import json
import os

from app.lib.council import (
    ADVISORS,
    Budget,
    advise,
    blind_review,
    chairman,
    complexity,
    route,
)


def test_router_bands():
    assert route(1) == "rules" and route(3) == "rules"
    assert route(4) == "fast" and route(6) == "fast"
    assert route(7) == "full" and route(10) == "full"


def test_complexity_counts_flags():
    assert complexity({}) <= 3
    many = {
        f: True
        for f in [
            "ambiguous_employer",
            "agency",
            "duplicate",
            "quality_uncertain",
            "competition_uncertain",
            "unusual_jd",
            "fit_ambiguous",
            "high_value",
        ]
    }
    assert complexity(many) >= 7


def test_advisor_coverage():
    ev = {
        "employer": "Acme",
        "verification": "VERIFIED",
        "jd_words": 900,
        "competition": "LOW",
        "fit": 92,
        "opportunity": 90,
        "source_confidence": 0.8,
    }
    for a in ADVISORS:
        v = advise(a, ev)
        assert v["decision"] in ("APPLY", "REVIEW", "WATCH", "SKIP")
        assert 0 <= v["confidence"] <= 1 and len(v["reasoning"]) > 5


def test_blind_review_anonymized_and_complete():
    votes = {
        a: advise(
            a,
            {
                "employer": "Acme",
                "verification": "VERIFIED",
                "jd_words": 900,
                "competition": "LOW",
                "fit": 92,
                "opportunity": 90,
                "source_confidence": 0.8,
            },
        )
        for a in ADVISORS
    }
    r = blind_review("verifier", votes)
    assert "verifier" not in r["scores"] and len(r["scores"]) == len(ADVISORS) - 1
    assert set(next(iter(r["scores"].values()))) == {
        "correctness",
        "evidence",
        "completeness",
        "uncertainty",
        "competition_reasoning",
    }


def test_chairman_majority_and_dissent():
    votes = {
        "a": {"decision": "APPLY", "confidence": 0.8, "reasoning": "strong fit here"},
        "b": {"decision": "APPLY", "confidence": 0.7, "reasoning": "good role here"},
        "c": {
            "decision": "REVIEW",
            "confidence": 0.6,
            "reasoning": "competition unknown here",
        },
    }
    v = chairman({"employer": "Acme", "fit": 90, "opportunity": 88}, votes, [])
    assert v["recommendation"] == "APPLY" and len(v["dissent"]) == 1
    assert v["first_step"] and v["confidence"] > 0.5


def test_chairman_tie_resolves_cautious():
    votes = {
        "a": {"decision": "APPLY", "confidence": 0.8, "reasoning": "fit is great here"},
        "b": {"decision": "REVIEW", "confidence": 0.8, "reasoning": "check gaps here"},
    }
    assert chairman({}, votes, [])["recommendation"] == "REVIEW"


def test_chairman_safety_caps():
    base = {"decision": "APPLY", "confidence": 0.9, "reasoning": "looks great here"}
    votes = {a: dict(base) for a in ("x", "y")}
    assert chairman({"expired": True}, votes, [])["recommendation"] == "SKIP"
    assert chairman({"employer": "UNKNOWN"}, votes, [])["recommendation"] == "REVIEW"
    assert chairman({"duplicate": True}, votes, [])["recommendation"] == "WATCH"


def test_budget_cache_and_cap():
    b = Budget(full_per_day=1)
    ev = {
        "employer": "Acme",
        "verification": "VERIFIED",
        "jd_words": 900,
        "competition": "LOW",
        "fit": 92,
        "opportunity": 90,
        "source_confidence": 0.8,
        "ambiguous_employer": True,
        "agency": True,
        "duplicate": True,
        "quality_uncertain": True,
        "competition_uncertain": True,
        "unusual_jd": True,
        "fit_ambiguous": True,
        "high_value": True,
    }
    first = b.verdict(ev, "k1")
    assert first["mode"] == "full" and first["cached"] is False
    assert b.verdict(ev, "k1")["cached"] is True
    second = b.verdict(ev, "k2")  # budget exhausted -> fast, still decides
    assert second["mode"] == "fast" and second["verdict"]["recommendation"] in (
        "APPLY",
        "REVIEW",
        "WATCH",
        "SKIP",
    )


def test_budget_rules_mode_is_free():
    b = Budget()
    out = b.verdict({"employer": "Acme"}, "k")
    assert out["mode"] == "rules" and b.used_full == 0


GOLDEN = os.path.join(
    os.path.dirname(__file__),
    "..",
    "..",
    "research",
    "evals",
    "discovery",
    "golden.json",
)


def test_golden_evals():
    """§62: every council change runs the golden set. Failures block adoption."""
    with open(GOLDEN) as f:
        cases = json.load(f)["cases"]
    assert len(cases) == 8
    failures = []
    b = Budget()
    for c in cases:
        out = b.verdict(c["evidence"], c["id"])
        got = out["verdict"]["recommendation"]
        if got != c["expected"]:
            failures.append(f"{c['id']}: expected {c['expected']}, got {got}")
        if c.get("expect_dissent") and not out["verdict"]["dissent"]:
            failures.append(f"{c['id']}: expected dissent, got none")
    assert not failures, failures
