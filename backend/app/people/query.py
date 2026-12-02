"""Deterministic query interpreter (no LLM, no network). An LLM may later only
propose this same typed structure; validation stays here."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CITIES = [
    "pune",
    "bangalore",
    "bengaluru",
    "mumbai",
    "delhi",
    "hyderabad",
    "chennai",
    "gurgaon",
    "noida",
    "london",
    "berlin",
    "remote",
    "new york",
    "san francisco",
    "singapore",
]
ROLE_SYNONYMS = {
    "ai": [
        "ai",
        "machine learning",
        "ml",
        "llm",
        "data scientist",
        "applied scientist",
        "solutions",
    ],
    "ml": ["machine learning", "ml", "ai"],
}


@dataclass
class Parsed:
    intent: str  # jobs | people_at_company | recruiting_contacts | person_contact | person_evidence
    city: str = ""
    role_terms: list[str] = field(default_factory=list)
    company: str = ""
    person: str = ""
    want_contacts: bool = False
    raw: str = ""


def parse(q: str) -> Parsed:
    raw = q.strip().rstrip(".?! ")
    low = raw.lower()
    city = next((c for c in CITIES if re.search(rf"\b{c}\b", low)), "")
    if city == "bengaluru":
        city = "bangalore"
    m = re.search(
        r"(?:evidence|proof)\b.*?\b(?:that\s+)?([A-Z][\w'\-]+(?:\s[A-Z][\w'\-]+)+)\s+(?:currently\s+)?works?\s+at\s+([\w .&\-]+?)\s*$",
        raw,
    )
    if m:
        return Parsed(
            "person_evidence", person=m.group(1), company=m.group(2).strip(), raw=raw
        )
    m = re.search(
        r"(?:contact|email|reach)\w*\s+(?:channels?\s+)?(?:for|of)\s+([A-Z][\w'\-]+(?:\s[A-Z][\w'\-]+)+)",
        raw,
    )
    if m:
        return Parsed("person_contact", person=m.group(1), raw=raw)
    m = re.search(
        r"\bat\s+(?!companies\b|startups\b)([\w .&\-]+?)(?:\s+company)?\s*$",
        raw,
        re.IGNORECASE,
    )
    company = m.group(1).strip() if m else ""
    if re.search(r"recruit|talent|hiring manager|hr\b", low) and company:
        return Parsed("recruiting_contacts", company=company, raw=raw)
    if company and re.search(
        r"engineer|developer|people|professional|employee|staff|working", low
    ):
        return Parsed(
            "people_at_company",
            company=company,
            role_terms=["engineer"] if re.search("engineer|developer", low) else [],
            raw=raw,
        )
    roles: list[str] = []
    mr = re.search(
        r"hiring\s+(?:for\s+)?(.+?)(?:\s+(?:in|at)\s+\w+.*)?(?:\s+and\b.*)?$",
        raw,
        re.IGNORECASE,
    )
    phrase = mr.group(1) if mr else raw
    for tok in re.findall(r"[A-Za-z+#]+", phrase.lower()):
        if tok in (
            "ai",
            "ml",
            "llm",
            "engineer",
            "engineers",
            "developer",
            "developers",
            "solutions",
            "data",
            "backend",
            "frontend",
            "software",
            "recruiter",
            "scientist",
            "scientists",
            "designer",
            "product",
            "devops",
            "sre",
            "security",
        ):
            roles.append(
                tok.rstrip("s") if tok.endswith("s") and tok not in ("ai",) else tok
            )
    return Parsed(
        "jobs",
        city=city,
        role_terms=list(dict.fromkeys(roles)),
        want_contacts=bool(
            re.search(r"contact|manager|recruit|professional|people", low)
        ),
        raw=raw,
    )


def job_matches(job: dict, p: Parsed) -> bool:
    loc = (job["location"] or "").lower()
    if (
        p.city
        and p.city not in loc
        and not (p.city == "bangalore" and "bengaluru" in loc)
    ):
        return False
    title = (job["title"] + " " + (job.get("department") or "")).lower()
    for t in p.role_terms:
        if t in ("engineer", "developer", "software"):
            continue
        syn = ROLE_SYNONYMS.get(t, [t])
        if not any(re.search(rf"\b{re.escape(s)}s?\b", title) for s in syn):
            return False
    return not (
        any(t in p.role_terms for t in ("engineer", "developer"))
        and not re.search(r"engineer|developer|architect|sre|scientist", title)
    )
