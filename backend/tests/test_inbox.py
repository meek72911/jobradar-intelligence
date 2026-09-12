from app.lib.inbox import parse_status


def test_interview_detected():
    assert (
        parse_status("Next steps", "We'd love to schedule a call for an interview")[
            "status"
        ]
        == "Interviewing"
    )


def test_reject_detected():
    assert (
        parse_status("Update", "We've decided to move forward with other candidates")[
            "status"
        ]
        == "Rejected/Ghosted"
    )


def test_offer_detected():
    assert (
        parse_status("Offer", "We are pleased to offer you the role, see offer letter")[
            "status"
        ]
        == "Offer"
    )


def test_applied_detected():
    assert (
        parse_status("Thanks", "Your application received, thanks for applying")[
            "status"
        ]
        == "Applied"
    )


def test_unknown_for_noise():
    r = parse_status("Newsletter", "Your weekly digest is here")
    assert r == {"status": "unknown", "confidence": 0.0}


def test_offer_beats_interview_keywords():
    r = parse_status("Offer + interview", "offer letter attached; interview loop done")
    assert r["status"] == "Offer"
