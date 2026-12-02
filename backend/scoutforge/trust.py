"""Vacancy trust states. A job posting is a claim, not a fact: JSON-LD or a pretty link says a page
ASSERTS a role; only the role's own detail page showing live open-vacancy signals upgrades to active_verified.

States:
  candidate            heuristic link match only; the job's own page was not confirmed
  structured_observed  JSON-LD JobPosting seen on the company's own domain; NOT proof the vacancy is open
  active_verified      the job's own detail page was fetched and shows open signals (apply affordance)
                       with no closed signals
  closed               detail page shows closed/expired signals, or the apply URL is gone (404/410)
  stale                not re-confirmed within the staleness window
  rejected             classified as not a real vacancy (category page, board domain, junk title)

Every transition writes a job_trust_events row with a human-readable reason and the source URL.
"""
from __future__ import annotations
import re

CANDIDATE = "candidate"
STRUCTURED = "structured_observed"
ACTIVE = "active_verified"
CLOSED = "closed"
STALE = "stale"
REJECTED = "rejected"

STATES = (CANDIDATE, STRUCTURED, ACTIVE, CLOSED, STALE, REJECTED)

# Deliberately specific: the bare word "apply" appears in nav junk and marketing copy.
OPEN_RE = re.compile(r"\bapply (now|online|today|here|for this (job|role|position))\b"
                     r"|submit (your )?application|fill (out|in) the application|application form below"
                     r"|easy apply|i.m interested", re.I)
# Standalone capital-A "Apply": real career sites overwhelmingly label the button just "Apply".
# Case-sensitive so prose like "we apply ML" does not match; safe because detail_signal only
# runs on pages already identified as job detail pages. itertext keeps the button its own token.
APPLY_CTA = re.compile(r"(?<![A-Za-z])Apply(?![A-Za-z])")   # capital-A token: the button; lowercase prose 'apply' stays out
CLOSED_RE = re.compile(r"no longer available|no longer accepting|position (has been|is|was) filled"
                       r"|role (has been|is|was) filled|applications? (are )?(now )?closed"
                       r"|this (job|role|position|posting|vacancy) (is|has been) (closed|filled|removed)"
                       r"|job (has )?expired|posting (has )?expired|page (was )?not found"
                       r"|job is currently unavailable|currently unavailable|vacancy (is|has been) (closed|filled)", re.I)


def detail_signal(text: str) -> tuple[str | None, str]:
    """Classify a fetched job detail page from its text. Closed beats open when both appear
    (archived pages often keep the apply button but add a closed banner)."""
    t = (text or "")[:60000]
    m = CLOSED_RE.search(t)
    if m:
        return "closed", f"closed signal: '{m.group(0)}'"
    m = OPEN_RE.search(t)
    if m:
        return "open", f"open signal: '{m.group(0)}'"
    if APPLY_CTA.search(t):
        return "open", "open signal: standalone 'Apply' button"
    return None, "no open/closed signals on detail page"


def initial_state(method: str) -> str:
    return STRUCTURED if method == "jsonld" else CANDIDATE


def transition(cur: str, event: str, reason: str) -> tuple[str, str | None]:
    """(new_state, explanation) - explanation None means no change.
    Events: structured_seen, heuristic_seen, detail_open, detail_closed, gone, stale.
    JSON-LD alone (structured_seen) can never reach active_verified."""
    if event in ("detail_closed", "gone"):
        if cur == REJECTED:
            return cur, None
        if cur == CLOSED:
            return cur, None
        return CLOSED, reason
    if event == "detail_open":
        if cur in (CANDIDATE, STRUCTURED):
            return ACTIVE, reason
        if cur == CLOSED:
            return ACTIVE, reason + " (reopened: detail page live again)"
        return cur, None
    if event == "structured_seen":
        if cur == CANDIDATE:
            return STRUCTURED, reason
        return cur, None
    if event == "heuristic_seen":
        return cur, None                      # candidate is the floor; never downgrades
    if event == "stale":
        if cur in (CANDIDATE, STRUCTURED, ACTIVE):
            return STALE, reason
        return cur, None
    if event == "rejected":
        return REJECTED, reason
    return cur, None
