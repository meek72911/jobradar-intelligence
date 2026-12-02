"""Identity matching. A person is (company, normalized full name). Similar names are
NEVER merged; near-duplicates are only flagged for the UI."""

from __future__ import annotations

import hashlib
import re

from .extract import norm_name

FREEMAIL = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "proton.me",
    "protonmail.com",
    "icloud.com",
    "aol.com",
    "rediffmail.com",
    "live.com",
    "yahoo.co.in",
}
ROLE_LOCALS = {
    "careers",
    "jobs",
    "hr",
    "recruiting",
    "recruitment",
    "talent",
    "people",
    "hiring",
    "join",
    "contact",
    "hello",
    "info",
    "team",
    "work",
}
RECRUIT = re.compile(
    r"recruit|talent|people (ops|operations|partner|team)|\bhr\b|human resources|sourcer|hiring manager",
    re.IGNORECASE,
)
ENGINEER = re.compile(
    r"engineer|developer|architect|sre|devops|programmer", re.IGNORECASE
)
BOARD = re.compile(
    r"independent director|board (member|of directors)|\binvestor\b|private equity|venture|advisor|advisory|\bdirector,? (at|of) [A-Z][\w ]+ (capital|partners|ventures)",
    re.IGNORECASE,
)
LEADER = re.compile(
    r"founder|ceo|cto|coo|chief|head of|vp\b|vice president|director|president|principal",
    re.IGNORECASE,
)


def person_id(company_id: str, name: str) -> str:
    return (
        "p_" + hashlib.sha1(f"{company_id}|{norm_name(name)}".encode()).hexdigest()[:14]
    )


def role_category(title: str) -> str:
    if BOARD.search(title):
        return "board_or_advisor"
    if RECRUIT.search(title):
        return "recruiting"
    if ENGINEER.search(title):
        return "engineering"
    if LEADER.search(title):
        return "leadership"
    return "other"


def domain_ok(email: str, company_domain: str, alts: list[str]) -> bool:
    d = email.rsplit("@", 1)[-1].lower()
    if d in FREEMAIL:
        return False
    for base in [company_domain, *alts]:
        base = base.lower().lstrip(".")
        if base and (d == base or d.endswith("." + base)):
            return True
    return False


def local_matches_name(local: str, name: str) -> bool:
    toks = norm_name(name).split()
    if len(toks) < 2:
        return False
    f, l = toks[0], toks[-1]
    loc = re.sub(r"[^a-z]", "", local.lower())
    return (
        loc in {f, l, f + l, l + f, f[0] + l, f + l[0], f[0] + "" + l}
        or (f in loc and l in loc)
        or loc.startswith(f[0] + l)
    )


def possible_duplicates(people: list[dict]) -> dict[str, list[str]]:
    """Flag same last name + same first initial within one company. Never merges."""
    out: dict[str, list[str]] = {}
    for a in people:
        ta = a["norm_name"].split()
        for b in people:
            if a["id"] >= b["id"]:
                continue
            tb = b["norm_name"].split()
            if ta[-1] == tb[-1] and ta[0][0] == tb[0][0]:
                out.setdefault(a["id"], []).append(b["id"])
                out.setdefault(b["id"], []).append(a["id"])
    return out
