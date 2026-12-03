"""Poll one official announcement page daily. Leads do not establish company
identity, headquarters, financing, or hiring. Never follow source links."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCE_SLUG = "venture-center-seed-fund"
SOURCE_URL = "https://seedfund.venturecenter.co.in/announcements/"
FEED_URL = (
    "https://seedfund.venturecenter.co.in/wp-json/wp/v2/pages/437"
    "?_fields=id,modified_gmt,link,content"
)
MAX_BYTES = 256_000
MAX_ROWS = 250
PREFIX = re.compile(r"^(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2})\s*[-–—]\s*(.+)$")
MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
MONTH_NUMBER = {
    label: i for i, month in enumerate(MONTHS, 1) for label in (month, month[:3])
}
OWN_HOSTS = {
    "seedfund.venturecenter.co.in",
    "www.venturecenter.co.in",
    "venturecenter.co.in",
}


class DiscoveryFeedError(RuntimeError):
    """Source unavailable or broken; do not replace a prior snapshot."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _ListRows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.depth = 0
        self.text = []
        self.links = []
        self.ignored = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.ignored += 1
        elif not self.ignored:
            if tag == "li":
                self.depth += 1
            elif self.depth and tag == "a":
                self.links.extend(v for k, v in attrs if k == "href" and v)

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.ignored = max(0, self.ignored - 1)
        elif not self.ignored and tag == "li" and self.depth:
            self.depth -= 1
            if not self.depth:
                self.rows.append(("".join(self.text), self.links))
                self.text, self.links = [], []
                if len(self.rows) > MAX_ROWS:
                    raise DiscoveryFeedError("announcement list exceeds row limit")

    def handle_data(self, data):
        if self.depth and not self.ignored:
            self.text.append(data)


def _normalise(text):
    text = unicodedata.normalize("NFKC", text)
    return " ".join(
        "".join(
            " " if c.isspace() else c
            for c in text
            if c.isspace() or not unicodedata.category(c).startswith("C")
        ).split()
    )


def _publisher_link(link):
    if len(link) > 1024 or any(c.isspace() for c in link) or "\\" in link:
        return None
    try:
        p = urlsplit(urljoin(SOURCE_URL, link))
        if p.scheme == "https" and p.netloc in OWN_HOSTS and p.path.startswith("/"):
            return urlunsplit(("https", p.netloc, p.path, "", ""))
    except ValueError:
        pass
    return None


def _fingerprint(value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def parse_company_discovery(payload: bytes):
    """Return canonical snapshot fingerprint, timestamp and attributed leads."""
    if len(payload) > MAX_BYTES:
        raise DiscoveryFeedError("announcement response exceeds byte limit")
    try:
        page = json.loads(payload)
        if page["id"] != 437 or page["link"] != SOURCE_URL:
            raise ValueError("publisher page identity changed")
        modified_at = datetime.fromisoformat(page["modified_gmt"])
        if modified_at.tzinfo is not None:
            raise ValueError("expected WordPress UTC timestamp without offset")
        parser = _ListRows()
        parser.feed(page["content"]["rendered"])
        parser.close()
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise DiscoveryFeedError("unexpected announcement response format") from exc
    if parser.depth:
        raise DiscoveryFeedError("incomplete announcement list")

    rows = {}
    for raw, links in parser.rows:
        match = PREFIX.fullmatch(_normalise(raw))
        if not match:
            continue
        day, month, year, label = match.groups()
        try:
            event_date = date(
                int(year), MONTH_NUMBER[month.lower()], int(day)
            ).isoformat()
        except (ValueError, KeyError):
            continue
        if not any(c.isalpha() for c in label):
            continue
        link = next((url for href in links if (url := _publisher_link(href))), None)
        evidence_id = _fingerprint((SOURCE_SLUG, event_date, label.casefold(), link))
        rows[evidence_id] = {
            "evidence_id": evidence_id,
            "publisher_url": SOURCE_URL,
            "event_date": event_date,
            "evidence_link": link,
            "label": label[:120],
        }
    if not rows:
        raise DiscoveryFeedError("no parseable dated announcement rows")
    candidates = sorted(
        rows.values(), key=lambda r: (r["event_date"], r["evidence_id"]), reverse=True
    )
    return _fingerprint(sorted(rows)), modified_at.isoformat() + "Z", candidates


def _etag(value):
    if isinstance(value, str) and re.fullmatch(
        r'(?:W/)?"[\x21\x23-\x7e]{0,200}"', value
    ):
        return value
    return None


def fetch_company_discovery(
    *, previous_etag: str | None = None, previous_fingerprint: str | None = None
):
    """Fetch one fixed resource; leave scheduling and storage to the caller."""
    headers = {"Accept": "application/json", "User-Agent": "JobRadar/1.0"}
    prior_etag = _etag(previous_etag) if previous_fingerprint else None
    if prior_etag:
        headers["If-None-Match"] = prior_etag
    req = Request(FEED_URL, headers=headers, method="GET")
    try:
        with build_opener(_NoRedirect()).open(req, timeout=12) as response:
            if (
                response.status != 200
                or response.headers.get_content_type() != "application/json"
            ):
                raise DiscoveryFeedError("unexpected announcement response")
            etag = _etag(response.headers.get("ETag"))
            fingerprint, modified_at, candidates = parse_company_discovery(
                response.read(MAX_BYTES + 1)
            )
    except HTTPError as exc:
        with exc:
            if exc.code != 304 or not prior_etag:
                raise DiscoveryFeedError(
                    f"announcement HTTP status {exc.code}"
                ) from exc
            etag = _etag(exc.headers.get("ETag")) or prior_etag
        fingerprint, modified_at, candidates = previous_fingerprint, None, []
    except OSError as exc:
        raise DiscoveryFeedError("announcement request failed") from exc

    changed = fingerprint != previous_fingerprint
    return {
        "status": "changed" if changed else "unchanged",
        "etag": etag,
        "fingerprint": fingerprint,
        "source_url": SOURCE_URL,
        "modified_at": modified_at,
        "candidates": candidates if changed else [],
    }
