"""Verify a published employer's role-specific application instructions in static HTML."""

import re
from urllib.parse import urlsplit

from scoutforge.urls import canonicalize, registrable_domain

from .direct_careers import CLOSED, _job

_ROLE_PATH = re.compile(
    r"/(?:careers?|jobs?|openings|positions)/([a-z0-9-]+)", re.IGNORECASE
)
_EXPERIENCE = re.compile(
    r"[0-9]{1,2}(?:\s*[-–]\s*[0-9]{1,2})?\+?\s+years?", re.IGNORECASE
)
_MAIL_DOMAIN = re.compile(
    r"\b(?:jobs|hr|hiring|careers|recruitment)@([a-z0-9.-]+\.[a-z]{2,})\b",
    re.IGNORECASE,
)
_CLOSE = re.compile(
    r"\b(?:job (?:has )?expired|no longer open|closed for applications)\b",
    re.IGNORECASE,
)


def mail_application_job(tree, url: str, company_id: str) -> list[dict]:
    """Require consistent title, canonical URL, role metadata, and a role-bound recruiting inbox."""
    path = _ROLE_PATH.fullmatch(urlsplit(url).path.rstrip("/"))
    headings = tree.xpath(
        "//h1[not(ancestor-or-self::*[@hidden or @aria-hidden='true'])]"
    )
    if not path or not headings:
        return []
    title = " ".join(headings[0].text_content().split())
    if re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-") != path.group(1):
        return []
    og_title = tree.xpath('//meta[@property="og:title"]/@content')
    og_url = tree.xpath('//meta[@property="og:url"]/@content')
    if not og_title or title != og_title[0].split("|")[0].strip() or len(og_url) != 1:
        return []
    if canonicalize(og_url[0]) != canonicalize(url):
        return []
    meta = headings[0].getnext()
    if meta is None:
        return []
    fields = [text.strip() for text in meta.itertext() if text.strip()]
    if len(fields) != 2 or not _EXPERIENCE.fullmatch(fields[1]):
        return []
    location, experience = fields
    if not re.fullmatch(r"[A-Za-z][A-Za-z ,/-]{1,79}", location):
        return []

    sections = tree.xpath("//h1|//h2|//h3")
    apply_sections = [
        node
        for node in sections
        if node.text_content().strip().casefold()
        in {"apply via mail", "apply by email", "apply via email"}
        and not node.xpath("ancestor-or-self::*[@hidden or @aria-hidden='true']")
    ]
    if len(apply_sections) != 1:
        return []
    instruction_lines = [
        " ".join(" ".join(node.itertext()).split())
        for node in apply_sections[0]
        .getparent()
        .xpath(".//p[not(ancestor-or-self::*[@hidden or @aria-hidden='true'])]")
    ]
    employer = registrable_domain(urlsplit(url).hostname or "")
    if not any(
        registrable_domain(domain) == employer
        for line in instruction_lines
        if re.search(r"\b(application|resume|cv)\b", line, re.IGNORECASE)
        for domain in _MAIL_DOMAIN.findall(line)
    ):
        return []
    if not any(
        re.search(r"\bsubject(?: line)?\b", line, re.IGNORECASE)
        and title.casefold() in line.casefold()
        for line in instruction_lines
    ):
        return []

    content = " ".join(
        tree.xpath(
            "//body//text()[not(ancestor::script or ancestor::style or ancestor::template or ancestor::noscript or ancestor::*[@hidden or @aria-hidden='true'])]"
        )
    )
    if CLOSED.search(content) or _CLOSE.search(content) or len(content) < 200:
        return []
    required = any(
        re.search(
            r"what we['’]re looking for|requirements|qualifications",
            h.text_content(),
            re.IGNORECASE,
        )
        for h in sections
    )
    duties = any(
        re.search(
            r"what you['’]ll do|responsibilities|role overview",
            h.text_content(),
            re.IGNORECASE,
        )
        for h in sections
    )
    if not required or not duties:
        return []
    return [
        _job(
            company_id,
            canonicalize(url),
            title,
            location,
            f"{experience} of experience. {content}",
        )
    ]
