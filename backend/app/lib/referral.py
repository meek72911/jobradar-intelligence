"""Phase 4 referral channel. Passive discovery + draft-only outreach.
No auto-send, no auto-DM — drafts are copied/sent manually by the user."""

REFERRAL_WORDS = [
    "referral",
    "refer you",
    "happy to refer",
    "looking for",
    "we're hiring",
    "my team is hiring",
]


def extract_signals(posts: list[dict]) -> list[dict]:
    """Pure: public posts -> referral signals (posting_id may be None = unmatched company)."""
    out = []
    for p in posts:
        text = f"{p.get('title', '')} {p.get('text', '')}".lower()
        if any(w in text for w in REFERRAL_WORDS):
            out.append(
                {
                    "posting_id": p.get("posting_id"),
                    "employee_post_url": p.get("url", ""),
                    "signal_text": (p.get("text") or "")[:500],
                }
            )
    return out


def draft_referral_request(name: str, role: str, fact_bullets: list[str]) -> str:
    """Draft from REAL resume facts only. Caller must pass facts extracted from source resume."""
    if not fact_bullets:
        raise ValueError("referral drafts require at least one real resume fact")
    bullets = "\n".join(f"- {b}" for b in fact_bullets[:4])
    return (
        f"Hi {name}, I saw your team is hiring for {role}. "
        f"I'm applying and would be grateful for a referral if my background looks like a fit:\n"
        f"{bullets}\nNo worries at all if not — thanks either way!"
    )
