"""Benchmark: runs the real ingestion over the synthetic web and scores it against GOLDEN.
Usage: python -m benchmarks.people_benchmark  (from backend/)   Exit 1 if acceptance fails."""
from __future__ import annotations

import json
import sys
import time

from app.people.service import Service
from app.people.store import Store
from tests.people.fakeweb import GOLDEN, PAGES, REDIRECTS, FakeWeb

NAMES = {"acme.example": "Acme AI", "beta.example": "Beta Labs", "gamma.example": "Gamma", "delta.example": "Delta", "oldbrand.example": "OldBrand"}


def run() -> dict:
    web = FakeWeb(PAGES, REDIRECTS)
    st = Store()
    svc = Service(st, web)
    m = dict(expected_people=0, found_correct=0, wrong_person=0, fabricated_people=0, former_shown_current=0,
             emails_expected=0, emails_found=0, emails_forbidden_shown=0, emails_without_evidence=0,
             evidence_urls_not_fetched=0, latency_ms=0.0, companies=len(GOLDEN))
    t0 = time.time()
    for dom, g in GOLDEN.items():
        cid = svc.upsert_company(NAMES[dom], dom)
        svc.crawl_people(cid)
        people = {p["name"]: p for p in svc.people_at(cid, include_former=True)}
        m["expected_people"] += len(g["current"])
        for n, title in g["current"].items():
            if n in people and people[n]["status"] == "current" and people[n]["title"].replace("&amp;", "&") == title:
                m["found_correct"] += 1
            elif n in people:
                m["wrong_person"] += 1
        known = set(g["current"]) | set(g["former"])
        m["fabricated_people"] += sum(1 for n in people if n not in known)
        m["former_shown_current"] += sum(1 for n in g["former"] if n in people and people[n]["status"] == "current")
        shown = set()
        for p in people.values():
            shown |= {e["email"] for e in p["business_emails"]}
        shown |= {c["email"] for c in svc.company_contacts(cid)}
        m["emails_expected"] += len(g["emails"])
        m["emails_found"] += len(shown & g["emails"])
        m["emails_forbidden_shown"] += len(shown & g["forbidden_emails"]) + len(shown - g["emails"] - g["forbidden_emails"])
    m["latency_ms"] = round((time.time() - t0) * 1000, 1)
    m["emails_without_evidence"] = st.q("SELECT count(*) n FROM contacts c LEFT JOIN evidence e ON e.id=c.evidence_id WHERE e.id IS NULL")[0]["n"]
    fetched = set(web.fetched)
    m["evidence_urls_not_fetched"] = st.q("SELECT count(*) n FROM evidence")[0]["n"] - sum(
        1 for r in st.q("SELECT url FROM evidence") if r["url"] in fetched)
    m["person_recall"] = round(m["found_correct"] / m["expected_people"], 3)
    m["email_recall"] = round(m["emails_found"] / m["emails_expected"], 3)
    m["requests"] = web.request_count + len(web.fetched)
    m["cost_usd_per_query"] = 0.0
    m["pass"] = (m["wrong_person"] == 0 and m["fabricated_people"] == 0 and m["former_shown_current"] == 0 and
                 m["emails_forbidden_shown"] == 0 and m["emails_without_evidence"] == 0 and
                 m["evidence_urls_not_fetched"] == 0 and m["person_recall"] >= 0.99 and m["email_recall"] >= 0.99)
    return m


if __name__ == "__main__":
    r = run()
    print(json.dumps(r, indent=2))
    sys.exit(0 if r["pass"] else 1)
