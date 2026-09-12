"""Phase 3 inbox parsing. Classifies status emails; SUGGESTS tracker transitions only.
User confirms client-side — never auto-transitions to Offer/Rejected."""

INTERVIEW_WORDS = [
    "interview",
    "schedule a call",
    "next round",
    "phone screen",
    "onsite",
    "technical round",
]
REJECT_WORDS = [
    "not moving forward",
    "decided to move",
    "other candidates",
    "rejected",
    "unfortunately",
]
OFFER_WORDS = [
    "offer letter",
    "pleased to offer",
    "compensation package",
    "offer of employment",
]
APPLIED_WORDS = [
    "application received",
    "thanks for applying",
    "we received your application",
    "confirmation",
]
VERIFY_WORDS = [
    "verification",
    "verify your",
    "one-time",
    "otp",
    "confirmation code",
    "verify code",
]


def _has(words: list[str], text: str) -> bool:
    return any(w in text for w in words)


def parse_status(subject: str, snippet: str) -> dict:
    """Pure: subject+snippet -> {status, confidence}. Priority: offer > reject > interview > applied."""
    text = f"{subject or ''}\n{snippet or ''}".lower()
    if _has(OFFER_WORDS, text):
        return {"status": "Offer", "confidence": 0.85}
    if _has(REJECT_WORDS, text):
        return {"status": "Rejected/Ghosted", "confidence": 0.85}
    if _has(INTERVIEW_WORDS, text):
        return {"status": "Interviewing", "confidence": 0.8}
    if _has(VERIFY_WORDS, text):
        return {"status": "Verification", "confidence": 0.8}
    if _has(APPLIED_WORDS, text):
        return {"status": "Applied", "confidence": 0.9}
    return {"status": "unknown", "confidence": 0.0}
