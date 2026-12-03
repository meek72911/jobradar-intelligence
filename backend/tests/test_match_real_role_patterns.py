"""Regression cases distilled from official early-career benchmark listings."""

import pytest

from app.workers.matching import posting_eligible, score_posting


@pytest.fixture
def pune_profile():
    return {
        "location": "Pune",
        "locations": ["Pune", "India", "Remote"],
        "work_authorization": "India",
        "seniority": "entry",
        "target_roles": ["GenAI Automation Engineer", "Forward Deployed Engineer"],
    }


def job(title, description, **extras):
    return {
        "title": title,
        "location": "Pune, India",
        "jd_text": description,
        "verification": "VERIFIED",
        **extras,
    }


def test_tmlc_early_genai_engineer_alias_needs_relevant_duties(pune_profile):
    listing = job(
        "GenAI Engineer (0 to 3yrs)",
        "<p>Build GenAI applications using LLMs, RAG and AI agents.</p>"
        "<p>Deploy GenAI solutions for enterprise automation.</p>"
        "<p>0 to 3 years of experience in software development.</p>",
    )
    assert posting_eligible(listing, pune_profile)
    assert score_posting(listing, pune_profile)["reasons_json"]["role"] == (
        "GenAI Automation Engineer"
    )
    assert not posting_eligible({**listing, "title": "AI Engineer"}, pune_profile)
    assert not posting_eligible(
        {**listing, "title": "Senior GenAI Engineer"}, pune_profile
    )
    assert not posting_eligible(
        {
            **listing,
            "jd_text": "Our company sells GenAI automation. Your work is sales outreach.",
        },
        pune_profile,
    )
    assert not posting_eligible(
        {**listing, "location": "New York", "verification": "VERIFIED"}, pune_profile
    )


@pytest.mark.parametrize(
    ("description", "eligible"),
    [
        (
            (
                "<h2>Qualifications</h2><li>10+ years of software engineering experience"
                " with a track record of shipping production code.</li>"
            ),
            False,
        ),
        ("Requirements: 5–8 years of relevant backend experience.", False),
        ("What you bring: 4 to 6 years of professional experience.", False),
        ("2–5 years of hands-on engineering experience.", True),
        ("Nice to have: 5+ years of software engineering experience.", True),
        ("5+ years of software engineering experience would be preferred.", True),
        (
            (
                "Our team has 10+ years of software engineering experience. "
                "What we're looking for: 1–3 years of engineering experience."
            ),
            True,
        ),
        (
            (
                "Preferred qualifications: an open source project. "
                "Requirements: 10+ years of software engineering experience."
            ),
            False,
        ),
    ],
)
def test_forward_deployed_requirements_are_not_just_title_matches(
    pune_profile, description, eligible
):
    listing = job("Forward Deployed Engineer", description)
    assert posting_eligible(listing, pune_profile) is eligible
    assert (score_posting(listing, pune_profile) is not None) is eligible
