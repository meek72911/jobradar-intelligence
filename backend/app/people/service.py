"""Ingestion (crawl + jobs) and read-side search over the evidence store."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urljoin, urlsplit

from . import identity as ident
from .extract import PageExtract, extract_page, norm_name
from .safefetch import FetchResult, now_iso
from .sources import Fetcher, fetch_jobs
from .store import Store

TEAM_PATHS = [
    "/team",
    "/about",
    "/about-us",
    "/people",
    "/leadership",
    "/company",
    "/contact",
    "/careers",
]
HINT = re.compile(
    r"/(team|about|about-us|people|leadership|company|our-team|contact|careers)/?$",
    re.IGNORECASE,
)
MAX_PAGES = 6


def _id(domain: str) -> str:
    return "c_" + hashlib.sha1(domain.lower().encode()).hexdigest()[:12]


def _same_site(url: str, domain: str) -> bool:
    h = (urlsplit(url).hostname or "").lower()
    return h == domain or h.endswith("." + domain)


class Service:
    def __init__(self, store: Store, fetcher: Fetcher):
        self.s, self.f = store, fetcher

    # ---------- ingestion ----------
    def upsert_company(
        self,
        name: str,
        domain: str,
        ats: str = "",
        slug: str = "",
        alt_domains: list[str] | None = None,
    ) -> str:
        cid = _id(domain)
        with self.s.tx() as db:
            db.execute(
                "INSERT INTO companies(id,name,domain,alt_domains,ats,slug) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET name=excluded.name, alt_domains=excluded.alt_domains, ats=excluded.ats, slug=excluded.slug",
                (cid, name, domain.lower(), ",".join(alt_domains or []), ats, slug),
            )
        return cid

    def refresh_jobs(self, cid: str) -> dict:
        c = self.s.q("SELECT * FROM companies WHERE id=?", (cid,))[0]
        jobs, _api, err = (
            fetch_jobs(self.f, c["ats"], c["slug"]) if c["ats"] else ([], "", "no-ats")
        )
        at = now_iso()
        if err:
            return {"company": c["name"], "jobs": 0, "error": err}
        with self.s.tx() as db:
            db.execute(
                "DELETE FROM jobs WHERE company_id=?", (cid,)
            )  # replace snapshot: removed postings disappear
            for j in jobs:
                db.execute(
                    "INSERT OR IGNORE INTO jobs(id,company_id,title,location,department,url,posted_at,source,collected_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        "j_" + hashlib.sha1(j["url"].encode()).hexdigest()[:14],
                        cid,
                        j["title"],
                        j["location"],
                        j["department"],
                        j["url"],
                        j["posted_at"],
                        f"{c['ats']}:{c['slug']}",
                        at,
                    ),
                )
            db.execute("UPDATE companies SET jobs_at=? WHERE id=?", (at, cid))
        return {"company": c["name"], "jobs": len(jobs), "error": ""}

    def _candidate_pages(self, c: dict) -> list[str]:
        base = f"https://{c['domain']}"
        pages = [base + "/"]
        home = self.f.get(base + "/")
        seen = {base + "/"}
        found = []
        if home.ok:
            for h in extract_page(home.text).links:
                u = urljoin(home.final_url or base + "/", h).split("#")[0]
                if (
                    _same_site(u, c["domain"])
                    and HINT.search(urlsplit(u).path)
                    and u not in seen
                ):
                    seen.add(u)
                    found.append(u)
        for p in TEAM_PATHS:
            u = base + p
            if u not in seen:
                seen.add(u)
                found.append(u)
        return pages[:1] + found[: MAX_PAGES - 1], home

    def crawl_people(self, cid: str) -> dict:
        c = self.s.q("SELECT * FROM companies WHERE id=?", (cid,))[0]
        alts = [a for a in c["alt_domains"].split(",") if a]
        pages, home = self._candidate_pages(c)
        stats = {
            "pages_ok": 0,
            "pages_failed": 0,
            "robots_blocked": 0,
            "people": 0,
            "emails": 0,
        }
        seen_people: dict[str, dict] = {}
        page_emails: list[tuple[str, str, FetchResult]] = []
        for u in pages:
            r = (
                home
                if u.endswith(c["domain"] + "/") and home is not None
                else self.f.get(u)
            )
            if r.robots_blocked:
                stats["robots_blocked"] += 1
            if not r.ok:
                stats["pages_failed"] += 1
                continue
            stats["pages_ok"] += 1
            if not _same_site(r.final_url or u, c["domain"]) and not any(
                _same_site(r.final_url or u, a) for a in alts
            ):
                continue  # redirected off-site (e.g. rebrand): do not treat as company's own page
            ex: PageExtract = extract_page(r.text)
            on_home = urlsplit(r.final_url or u).path in ("", "/")
            for p in (
                () if on_home else ex.people
            ):  # homepages carry nav/testimonial cards, not staff lists
                k = norm_name(p.name)
                rec = seen_people.setdefault(
                    k, {"p": p, "pages": set(), "r": r, "jsonld": False}
                )
                rec["pages"].add(r.final_url or u)
                rec["jsonld"] |= p.method == "jsonld"
                if len(p.emails) > len(rec["p"].emails):
                    rec["p"], rec["r"] = p, r
            for e, ctx in ex.emails:
                page_emails.append((e, ctx, r))
        at = now_iso()
        with self.s.tx() as db:
            db.execute("DELETE FROM contacts WHERE company_id=?", (cid,))
            db.execute("DELETE FROM people WHERE company_id=?", (cid,))
            for k, rec in seen_people.items():
                p, r = rec["p"], rec["r"]
                score = (
                    0.55
                    + (0.15 if rec["jsonld"] else 0)
                    + (0.1 if len(rec["pages"]) > 1 else 0)
                    + (0.1 if p.profile_url else 0)
                )
                if p.former:
                    score = 0.2
                pid = ident.person_id(cid, p.name)
                ev = self.s.add_evidence(
                    r.final_url or r.url,
                    r.fetched_at or at,
                    p.snippet,
                    "team-page",
                    r.status,
                )
                db.execute(
                    "INSERT INTO people(id,company_id,name,norm_name,title,status,role_category,profile_url,confidence,pages_seen,evidence_id,first_seen,last_seen) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        pid,
                        cid,
                        p.name,
                        k,
                        p.title,
                        "former"
                        if p.former
                        else (
                            "non_employee"
                            if ident.role_category(p.title) == "board_or_advisor"
                            else "current"
                        ),
                        ident.role_category(p.title),
                        p.profile_url,
                        round(score, 2),
                        len(rec["pages"]),
                        ev,
                        at,
                        at,
                    ),
                )
                stats["people"] += 1
                for e in p.emails:
                    if ident.domain_ok(e, c["domain"], alts) and not p.former:
                        scope = (
                            "person"
                            if ident.local_matches_name(e.split("@")[0], p.name)
                            else "company_unattributed"
                        )
                        if scope == "person":
                            db.execute(
                                "INSERT OR IGNORE INTO contacts(company_id,person_id,email,label,scope,evidence_id) VALUES(?,?,?,?,?,?)",
                                (cid, pid, e, "PUBLICLY_OBSERVED", scope, ev),
                            )
                            stats["emails"] += 1
            attributed = {
                x["email"]
                for x in self.s.q(
                    "SELECT email FROM contacts WHERE company_id=?", (cid,)
                )
            }
            for e, ctx, r in page_emails:
                if e in attributed or not ident.domain_ok(e, c["domain"], alts):
                    continue
                scope = (
                    "company_role"
                    if e.split("@")[0] in ident.ROLE_LOCALS
                    else "company_unattributed"
                )
                ev = self.s.add_evidence(
                    r.final_url or r.url,
                    r.fetched_at or at,
                    ctx,
                    "page-email",
                    r.status,
                )
                db.execute(
                    "INSERT OR IGNORE INTO contacts(company_id,person_id,email,label,scope,evidence_id) VALUES(?,?,?,?,?,?)",
                    (cid, None, e, "PUBLICLY_OBSERVED", scope, ev),
                )
                attributed.add(e)
                stats["emails"] += 1
            db.execute("UPDATE companies SET crawled_at=? WHERE id=?", (at, cid))
        return stats

    # ---------- read side ----------
    def company_row(self, cid: str) -> dict | None:
        r = self.s.q("SELECT * FROM companies WHERE id=?", (cid,))
        return r[0] if r else None

    def find_company(self, text: str) -> dict | None:
        t = norm_name(text)
        for c in self.s.q("SELECT * FROM companies"):
            if norm_name(c["name"]) == t or c["domain"] == text.lower().strip():
                return c
        for c in self.s.q(
            "SELECT * FROM companies"
        ):  # prefix match on first word only if unique
            if (
                norm_name(c["name"]).split()[0:1] == t.split()[0:1]
                and len(t.split()) == 1
            ):
                return c
        return None

    def person_view(self, p: dict, comp: dict, dups: dict | None = None) -> dict:
        ev = self.s.q("SELECT * FROM evidence WHERE id=?", (p["evidence_id"],))[0]
        contacts = self.s.q(
            "SELECT c.email,c.label,c.scope,e.url,e.collected_at,e.snippet,e.id eid FROM contacts c JOIN evidence e ON e.id=c.evidence_id WHERE c.person_id=?",
            (p["id"],),
        )
        conf = p["confidence"]
        return {
            "id": p["id"],
            "name": p["name"],
            "title": p["title"],
            "company": comp["name"],
            "company_domain": comp["domain"],
            "company_id": comp["id"],
            "status": p["status"],
            "role_category": p["role_category"],
            "profile_url": p["profile_url"] or None,
            "business_emails": [
                {
                    "email": c["email"],
                    "label": c["label"],
                    "evidence_url": c["url"],
                    "collected_at": c["collected_at"],
                    "evidence_snippet": c["snippet"],
                    "evidence_id": c["eid"],
                }
                for c in contacts
            ],
            "email_status": "PUBLICLY OBSERVED"
            if contacts
            else "NO PUBLIC BUSINESS EMAIL FOUND",
            "evidence": {
                "id": ev["id"],
                "url": ev["url"],
                "collected_at": ev["collected_at"],
                "snippet": ev["snippet"],
                "kind": ev["kind"],
            },
            "confidence": conf,
            "confidence_label": "high"
            if conf >= 0.7
            else "medium"
            if conf >= 0.5
            else "low",
            "verification_status": "listed-on-official-company-page"
            if p["status"] == "current"
            else "marked-former-on-page",
            "possible_duplicates": (dups or {}).get(p["id"], []),
            "explanation": self._explain(p, comp, ev),
        }

    @staticmethod
    def _explain(p: dict, comp: dict, ev: dict) -> str:
        base = f"Listed as '{p['title']}' on {ev['url']} (collected {ev['collected_at'][:10]})."
        if p["role_category"] == "recruiting":
            base += " Title indicates a recruiting/talent role; this is not a claim that they own a specific opening."
        elif p["role_category"] == "engineering":
            base += " Engineering title; relevance to a given opening is not asserted."
        if p["status"] == "former":
            base += " The page text suggests this person is a former employee."
        return base

    def people_at(
        self, cid: str, category: str | None = None, include_former: bool = False
    ) -> list[dict]:
        comp = self.company_row(cid)
        rows = self.s.q(
            "SELECT * FROM people WHERE company_id=? ORDER BY confidence DESC, name",
            (cid,),
        )
        dups = ident.possible_duplicates(rows)
        return [
            self.person_view(p, comp, dups)
            for p in rows
            if (include_former or p["status"] == "current")
            and (not category or p["role_category"] == category)
        ]

    def company_contacts(self, cid: str) -> list[dict]:
        return [
            {
                "email": r["email"],
                "label": r["label"],
                "scope": r["scope"],
                "evidence_url": r["url"],
                "collected_at": r["collected_at"],
                "evidence_snippet": r["snippet"],
            }
            for r in self.s.q(
                "SELECT c.email,c.label,c.scope,e.url,e.collected_at,e.snippet FROM contacts c JOIN evidence e ON e.id=c.evidence_id WHERE c.company_id=? AND c.person_id IS NULL",
                (cid,),
            )
        ]
