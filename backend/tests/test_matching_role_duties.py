"""Replay first-party duty evidence through persistence and scoring."""

import pytest

from app.workers.direct_careers import _job
from app.workers.matching import score_posting

PROFILE = {
    "location": "Pune",
    "locations": ["Pune", "India", "Remote"],
    "seniority": "entry",
    "target_roles": ["AI Solutions Engineer", "GenAI Automation Engineer"],
}


def score(title, responsibilities, location="Pune", profile=PROFILE):
    posting = _job(
        "example", "https://example.com/careers/job", title, location, responsibilities
    )
    return score_posting({**posting, "verification": "VERIFIED"}, profile)


def test_india_alternative_title_retains_employer_duty_through_storage():
    # Distinctive, short excerpts from GoSuper's public AI System Engineer role.
    result = score(
        "AI System Engineer",
        "0-2 Years. Help build AI workflows for content generation.",
        "Bengaluru",
    )
    reason = result["reasons_json"]
    assert reason["geography"] == "India"
    assert reason["role"] == "GenAI Automation Engineer"
    assert reason["rule"] == "role_duties"
    assert reason["duty_evidence"] == "build ai workflows"


def test_client_implementation_matches_customer_role_and_internal_work_does_not():
    profile = {**PROFILE, "target_roles": ["AI Solutions Engineer"]}
    assert score(
        "Junior Implementation Consultant",
        "Deploy AI solutions for enterprise clients.",
        profile=profile,
    )
    assert not score(
        "Junior Implementation Consultant",
        "Deploy AI solutions for internal testing.",
        profile=profile,
    )


@pytest.mark.parametrize(
    "title, description, location",
    [
        (
            "Junior Implementation Consultant",
            "Our team builds AI agents. Sell software to clients.",
            "Pune",
        ),
        ("Senior AI Developer", "Develop LLM-powered agents. 0-2 years.", "Pune"),
        (
            "Junior AI Developer",
            "Develop LLM-powered agents. Minimum 5 years of engineering experience.",
            "Pune",
        ),
        (
            "Junior AI Developer",
            "Carry a sales quota. Develop LLM-powered agents.",
            "Pune",
        ),
        (
            "AI Solutions Engineer",
            "Carry a sales quota. Deploy AI solutions for clients.",
            "Pune",
        ),
        ("Junior AI Developer", "Develop LLM-powered agents.", "US-only remote"),
        ("Junior AI Developer", "Listed skills and topics: Python, LLMs.", "Pune"),
        ("AI System Engineer", "Build AI workflows.", "Bengaluru"),
    ],
)
def test_no_description_match_without_work_eligibility_and_early_career_evidence(
    title, description, location
):
    assert not score(title, description, location)


def test_mixed_units_are_preserved_on_job_evidence():
    row = _job(
        "c",
        "https://example.com/careers/job",
        "AI Developer",
        "Pune",
        "6 months to 1 year of experience. 5 years of experience preferred.",
    )
    assert "6 months to 1 year of experience" in row["jd_text"]
    assert "5 years" not in row["jd_text"]
