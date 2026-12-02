"""Search orchestration over stored data. Never fabricates: missing data is reported."""

from __future__ import annotations

from .query import Parsed, job_matches, parse
from .service import Service

DISCLAIMER = (
    "Companies are those in the local registry with a public job board; 'startup' status is not verified. "
    "People are only those publicly listed on the company's own pages; JS-rendered or blocked pages yield nothing."
)


def search(svc: Service, q: str, limit: int = 20) -> dict:
    p: Parsed = parse(q)
    out: dict = {
        "query": q,
        "interpreted": {
            "intent": p.intent,
            "city": p.city,
            "role_terms": p.role_terms,
            "company": p.company,
            "person": p.person,
        },
        "companies": [],
        "people": [],
        "company_contacts": [],
        "notes": [DISCLAIMER],
        "empty_reason": "",
    }
    s = svc.s
    if p.intent == "jobs":
        for c in s.q("SELECT * FROM companies ORDER BY name"):
            jobs = [
                j
                for j in s.q("SELECT * FROM jobs WHERE company_id=?", (c["id"],))
                if job_matches(j, p)
            ]
            if not jobs:
                continue
            entry = {
                "id": c["id"],
                "name": c["name"],
                "domain": c["domain"],
                "jobs_collected_at": c["jobs_at"],
                "crawled_at": c["crawled_at"] or None,
                "job_count": len(jobs),
                "jobs": [
                    {
                        "title": j["title"],
                        "location": j["location"],
                        "url": j["url"],
                        "department": j["department"],
                        "collected_at": j["collected_at"],
                    }
                    for j in jobs[:10]
                ],
            }
            if p.want_contacts:
                entry["recruiting_contacts"] = svc.people_at(c["id"], "recruiting")
                entry["company_contacts"] = svc.company_contacts(c["id"])
                out["people"].extend(entry["recruiting_contacts"])
            out["companies"].append(entry)
        out["companies"] = out["companies"][:limit]
        if not out["companies"]:
            out["empty_reason"] = (
                "no collected job postings matched; try refresh or a broader query"
            )
        return out
    if p.intent in ("people_at_company", "recruiting_contacts"):
        c = svc.find_company(p.company)
        if not c:
            out["empty_reason"] = (
                f"company '{p.company}' is not in the registry; add it first"
            )
            return out
        cat = (
            "recruiting"
            if p.intent == "recruiting_contacts"
            else ("engineering" if "engineer" in p.role_terms else None)
        )
        out["companies"] = [
            {
                "id": c["id"],
                "name": c["name"],
                "domain": c["domain"],
                "crawled_at": c["crawled_at"] or None,
            }
        ]
        out["people"] = svc.people_at(c["id"], cat)[:limit]
        out["company_contacts"] = svc.company_contacts(c["id"])
        if not out["people"]:
            out["empty_reason"] = (
                "no matching public people found on the company's own pages"
                if c["crawled_at"]
                else "company not crawled yet"
            )
        return out
    if p.intent in ("person_contact", "person_evidence"):
        from .extract import norm_name

        k = norm_name(p.person)
        rows = s.q(
            "SELECT p.*, c.id cid FROM people p JOIN companies c ON c.id=p.company_id WHERE p.norm_name=?",
            (k,),
        )
        if p.company:
            comp = svc.find_company(p.company)
            rows = [r for r in rows if comp and r["cid"] == comp["id"]]
        for r in rows:
            out["people"].append(svc.person_view(r, svc.company_row(r["cid"])))
        if len(rows) > 1 and not p.company:
            out["notes"].append(
                "Several different people share this name at different companies; they are not merged."
            )
        if not rows:
            out["empty_reason"] = "no one by that name found in collected company pages"
        return out
    return out
