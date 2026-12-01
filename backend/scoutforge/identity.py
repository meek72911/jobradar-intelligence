"""Independent identities for companies, documents, vacancies. Never merges on title alone."""
from __future__ import annotations
import re
from urllib.parse import urlsplit

from .changes import sha
from .urls import registrable_domain


DETAIL = re.compile(r"/(jobs?|positions?|openings?|roles?|vacanc\w+|careers?)/[^/?#]+", re.I)


def company_id(domain: str) -> str:
    return "co_" + sha(registrable_domain(domain))[:16]


def _n(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def job_id(cid: str, title: str, location: str, apply_url: str) -> str:
    sp = urlsplit(apply_url or "")
    path = (sp.netloc + sp.path).rstrip("/").lower()
    if DETAIL.search(sp.path or ""):
        # same detail URL == same vacancy, whether seen on a listing (no location) or on its own page
        return "job_" + sha(f"{cid}|url|{sp.path.rstrip(chr(47)).lower()}")[:20]
    return "job_" + sha(f"{cid}|{_n(title)}|{_n(location)}|{path}")[:20]
