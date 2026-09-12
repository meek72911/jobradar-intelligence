"""P3 tests: freshness, quality, competitiveness, competition, momentum, score, triage, brief."""

from datetime import datetime, timezone

from app.lib.opportunity import (
    candidate_competitiveness,
    competition_level,
    decide,
    freshness,
    hiring_momentum,
    job_quality,
    morning_brief,
    opportunity_score,
)

NOW = datetime(2026, 9, 12, 12, tzinfo=timezone.utc)


def test_freshness_levels():
    assert freshness("2026-09-12T00:00:00+00:00", now=NOW)["level"] == "HIGH"
    assert freshness("2026-09-10T00:00:00+00:00", now=NOW)["level"] == "MED"
    assert freshness("2026-08-01T00:00:00+00:00", now=NOW)["level"] == "LOW"
    bad = freshness("not-a-date", now=NOW)
    assert bad == {"score": 0.3, "level": "LOW", "age_h": None, "trusted_date": False}


def test_quality_separates_from_fit():
    q = job_quality(
        {
            "ats_type": "greenhouse",
            "jd_text": "x" * 3000,
            "salary_min": 1,
            "employer": "Acme",
        },
        "VERIFIED",
        {"score": 0.9},
    )
    assert q["score"] > 85 and set(q["parts"]) == {
        "source",
        "verification",
        "freshness",
        "jd",
        "salary",
        "employer",
    }
    q2 = job_quality(
        {"ats_type": "unknown", "jd_text": "short"}, "UNCERTAIN", {"score": 0.1}
    )
    assert q2["score"] < q["score"]


def test_competitiveness_weights_coverage():
    c = candidate_competitiveness(
        {"skill": 0.9, "experience": 0.9, "location": 1.0, "supported": 8, "total": 9},
        True,
        0.8,
    )
    assert c["score"] > 85
    c2 = candidate_competitiveness(
        {"skill": 0.2, "supported": 1, "total": 9}, False, 0.2
    )
    assert c2["score"] < 40


def test_competition_unknown_is_valid():
    assert competition_level({"has_data": False}) == {
        "level": "UNKNOWN",
        "confidence": 0.0,
        "why": ["insufficient evidence"],
    }
    low = competition_level({"age_h": 3, "team_size": 40})
    assert low["level"] == "LOW" and low["confidence"] >= 0.5
    high = competition_level(
        {"age_h": 200, "team_size": 9000, "duplicates": 4, "specificity": 0.1}
    )
    assert high["level"] == "HIGH"
    assert competition_level({})["level"] == "MEDIUM"


def test_momentum_bands():
    assert (
        hiring_momentum({"added_7d": 12, "eng_openings": 8, "added_24h": 2})["level"]
        == "HIGH"
    )
    assert hiring_momentum({})["level"] == "LOW"


def test_opportunity_exposes_components():
    o = opportunity_score(94, 91, 0.95, "LOW", 0.8)
    assert o["score"] >= 85
    assert set(o["parts"]) == {"fit", "quality", "freshness", "advantage", "momentum"}
    assert abs(sum(o["weights"].values()) - 1.0) < 1e-9
    assert opportunity_score(94, 91, 0.95, "HIGH", 0.8)["score"] < o["score"]


def test_triage():
    assert decide(94, "LOW") == "APPLY"
    assert decide(94, "HIGH") == "REVIEW"
    assert decide(70, "MEDIUM") == "REVIEW"
    assert decide(50, "MEDIUM") == "WATCH"
    assert decide(20, "HIGH") == "SKIP"


def test_brief_shape():
    b = morning_brief(
        {
            "checked": 1400,
            "matched": 210,
            "strong": 29,
            "low_competition": 8,
            "high_opportunity": 3,
        },
        [
            {
                "title": "BE",
                "company": "Acme",
                "opportunity": 94,
                "competition": "LOW",
                "posted": "24m ago",
                "why": ["a", "b", "c", "d", "e"],
            }
        ],
    )
    assert b["checked"] == 1400 and len(b["top"]) == 1
    assert len(b["top"][0]["why"]) == 4
