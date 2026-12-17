"""Deterministic extraction. JSON-LD first, then markup heuristics. Page text is data, never instructions.
Claims carry a method and a status: 'verified' only for structured markup on the company's own domain;
heuristic results are 'inferred' and never promoted."""
from __future__ import annotations
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from lxml import html as LH

from .urls import canonicalize, registrable_domain, same_site

JOB_URL = re.compile(r"/(jobs?|positions?|openings?|roles?|vacanc\w+|careers?/[^/]+)/[^/?#]+", re.I)
CAREERS_ANCHOR = re.compile(r"^\s*(careers?|jobs|join( us| our team)?|we.re hiring|open (roles|positions)|work with us)\s*$", re.I)


JOB_BOARDS = {"kalibrr.com", "weekday.works", "ycombinator.com", "workatastartup.com", "wellfound.com", "angel.co", "linkedin.com", "indeed.com",
              "naukri.com", "glassdoor.com", "ziprecruiter.com", "monster.com", "foundit.in", "instahyre.com", "cutshort.io", "remoteok.com", "weworkremotely.com",
              "standout.work"}   # hand review 2026-12-02: aggregator, not a company site
CATEGORY_TITLE = re.compile(r"\bjobs?\b|^top |^for \w+|^see |^view |^all |\bsolutions?\b|build stronger", re.I)
CATEGORY_PATH = re.compile(r"-jobs\b|/role/|/roles/for-|/solutions/|/for-[a-z-]+$|/jobs/(role|search|category|location)"
                           r"|/careers?/(dept|departments?|category|categories|teams?|functions?)/", re.I)
# Marketing "/roles/<plural-persona>" pages (agent.nexus/roles/sales, mezmo/roles/platform-engineers):
# product-audience pages, not postings. Trailing-s slug under /roles/ unless a known real-role ending.
PERSONA_ROLES = re.compile(r"/roles/[a-z0-9-]*s$", re.I)
_PERSONA_KEEP = re.compile(r"(success|saas|ops|analytics|systems|devops|ms|hris)$", re.I)
DETAIL_PATH = re.compile(r"/(jobs?|positions?|openings?|roles?|vacanc\w+|careers?)/[^/?#]+", re.I)
# Bare index pages: a link/JSON-LD url pointing at the listing itself is not a posting.
INDEX_PATH = re.compile(r"^/(careers?|jobs?|roles?|openings?|positions?|vacancies|work-with-us|join-us)/?$", re.I)
# ATS-hosted job detail pages live at /<board>/<uuid-or-id> with no /jobs/ segment.
ATS_HOSTS = {"ashbyhq.com", "lever.co", "greenhouse.io", "workable.com", "zohorecruit.com", "breezy.hr", "recruitee.com", "smartrecruiters.com"}
_ATS_ID = re.compile(r"^/[A-Za-z0-9_.-]+/[A-Za-z0-9-]{8,}/?(application)?/?$")


def is_detail_url(url: str) -> bool:
    """True when the URL can be a single job's own page (the only place trust may be promoted/demoted)."""
    u = urlsplit(url)
    ap = u.path.rstrip("/")
    if (PERSONA_ROLES.search(ap) and not _PERSONA_KEEP.search(ap)) or INDEX_PATH.search(ap):
        return False                     # marketing persona page or bare index: never promotes
    if DETAIL_PATH.search(u.path):
        return True
    host = registrable_domain(u.hostname or "")
    return host in ATS_HOSTS and bool(_ATS_ID.match(u.path))


def clean_title(t: str) -> str:
    t = re.sub(r"^Open role\s*/\s*\d+\s*", "", t)
    t = re.sub(r"((?:Engineer|Developer|Manager|Designer|Scientist|Analyst|Lead|Architect|Intern|Director|Executive|Recruiter|Specialist|Officer|\)))([A-Z][a-z]+(?:,? [A-Z][a-z]+)*)$", r"\1", t)
    t = re.split(r"\s*(?:Full-Time|Part-Time|Contract|Internship|•|\|)\s*", t)[0]
    return t.strip(" -–,")[:120]


def plausible_heuristic_job(page_url: str, apply_url: str, title: str) -> bool:
    if registrable_domain(urlsplit(page_url).hostname or "") in JOB_BOARDS:
        return False
    ap = urlsplit(apply_url).path.rstrip("/")
    if PERSONA_ROLES.search(ap) and not _PERSONA_KEEP.search(ap):
        return False
    if INDEX_PATH.search(ap):
        return False
    return bool(title) and len(title) <= 90 and not CATEGORY_TITLE.search(title) and not CATEGORY_PATH.search(ap)


@dataclass
class Job:
    title: str
    location: str = ""
    apply_url: str = ""
    description: str = ""
    method: str = "heuristic"
    status: str = "inferred"
    date_posted: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class Extraction:
    url: str
    title: str = ""
    company_name: str = ""
    text: str = ""
    links: list = field(default_factory=list)          # (abs_url, anchor)
    careers_links: list = field(default_factory=list)
    jobs: list = field(default_factory=list)
    org: dict = field(default_factory=dict)
    emails: list = field(default_factory=list)
    js_shell: bool = False


def _flatten(o):
    if isinstance(o, list):
        for i in o:
            yield from _flatten(i)
    elif isinstance(o, dict):
        if "@graph" in o:
            yield from _flatten(o["@graph"])
        yield o


def _type_is(o, name):
    t = o.get("@type")
    return name in (t if isinstance(t, list) else [t])


def _description(value):
    """Keep the complete published structured description."""
    try:
        return LH.fragment_fromstring(str(value or ""), create_parent="div").text_content().strip()
    except (ValueError, LH.etree.ParserError):
        return str(value or "").strip()


def _loc(o):
    jl = o.get("jobLocation")
    if isinstance(jl, list):
        jl = jl[0] if jl else None
    if isinstance(jl, dict):
        a = jl.get("address", jl)
        if isinstance(a, dict):
            return ", ".join(str(a.get(k)) for k in ("addressLocality", "addressRegion", "addressCountry") if a.get(k) and not isinstance(a.get(k), dict))
        return str(a)
    if o.get("jobLocationType") == "TELECOMMUTE":
        return "Remote"
    return ""


def extract(url: str, body: str) -> Extraction:
    ex = Extraction(url=url)
    if not body or len(body) < 20:
        return ex
    try:
        doc = LH.fromstring(body)
    except Exception:
        return ex
    for bad in doc.xpath("//script[not(@type='application/ld+json')]|//style|//noscript|//template|//svg"):
        if bad.tag == "script" or True:
            pass
    ld_blocks = [s.text_content() for s in doc.xpath("//script[@type='application/ld+json']")]
    for bad in doc.xpath("//script|//style|//noscript|//template|//svg"):
        bad.drop_tree()
    t = doc.xpath("//title")
    ex.title = (t[0].text_content().strip() if t else "")[:200]
    ex.text = re.sub(r"\s+", " ", " ".join(t for t in doc.itertext())).strip()[:200000]   # itertext keeps element boundaries ("fast</p><button>Apply" must not glue into "fastApply")
    host = urlsplit(url).hostname or ""
    og = doc.xpath("//meta[@property='og:site_name']/@content")
    if og:
        ex.company_name = og[0].strip()
    for blk in ld_blocks:
        try:
            data = json.loads(blk)
        except Exception:
            continue
        for o in _flatten(data):
            if _type_is(o, "Organization") or _type_is(o, "Corporation") or _type_is(o, "LocalBusiness"):
                ex.org = {k: o.get(k) for k in ("name", "url", "description", "sameAs", "foundingDate") if o.get(k)}
                if o.get("name") and not ex.company_name:
                    ex.company_name = str(o["name"])[:120]
            elif _type_is(o, "JobPosting") and o.get("title"):
                if registrable_domain(host) in JOB_BOARDS:
                    continue                      # board listing for another company, not a company job
                au = canonicalize(str(o.get("url") or o.get("directApply") and url or ""), base=url) or url
                if INDEX_PATH.search(urlsplit(au).path.rstrip("/") or "/"):
                    continue                      # JSON-LD pointing at the bare listing page is not a posting
                io = o.get("identifier")
                ex.jobs.append(Job(title=str(o["title"]).strip()[:200], location=_loc(o), apply_url=au,
                                   description=_description(o.get("description", "")),
                                   method="jsonld", status="verified" if same_site(url, au) else "inferred",
                                   date_posted=str(o.get("datePosted", "")), raw=o))
    if not ex.company_name and ex.title:
        ex.company_name = re.split(r"\s[|\-–·]\s", ex.title)[0].strip()[:120]
    seen = set()
    for a in doc.xpath("//a[@href]"):
        h = a.get("href", "").strip()
        if h.startswith(("mailto:", "tel:", "javascript:", "#")):
            if h.startswith("mailto:"):
                ex.emails.append(h[7:].split("?")[0])
            continue
        au = canonicalize(h, base=url)
        if not au or au in seen:
            continue
        seen.add(au)
        anchor = " ".join(a.text_content().split())[:120]
        ex.links.append((au, anchor))
        if same_site(url, au):
            if CAREERS_ANCHOR.match(anchor) or re.search(r"/(careers?|jobs)/?$", urlsplit(au).path, re.I):
                ex.careers_links.append(au)
    if not ex.jobs:                                  # heuristic job links (inferred only)
        for au, anchor in ex.links:
            if same_site(url, au) and JOB_URL.search(urlsplit(au).path) and 4 <= len(anchor) <= 120 \
                    and urlsplit(au).path.rstrip("/") != urlsplit(url).path.rstrip("/"):
                ct = clean_title(anchor)
                if plausible_heuristic_job(url, au, ct):
                    ex.jobs.append(Job(title=ct, apply_url=au, method="link-heuristic", status="inferred"))
    nscripts = len(LH.fromstring(body).xpath("//script[@src]")) if len(ex.text) < 400 else 0
    ex.js_shell = len(ex.text) < 400 and (nscripts > 0 or bool(re.search(r'id="(root|app|__next)"', body)))
    return ex
