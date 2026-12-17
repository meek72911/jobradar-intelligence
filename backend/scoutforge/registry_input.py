"""One canonical TSV parser for every ScoutForge collection lane.

Portfolio/source URLs describe discovery provenance, not an employer website.
Only the explicit website fields may seed crawling; unknown domains remain
unknown rather than guessed from company names or investor URLs.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
from urllib.parse import urldefrag, urlsplit


def split_source_urls(value: str | None) -> list[str]:
    """Normalize pipe-delimited HTTP(S) seeds and explicit bare domain names."""
    urls: list[str] = []
    for part in re.split(r"\s*\|\s*", value or ""):
        url = part.strip()
        if not url or re.search(r"\s", url):
            continue
        if "://" not in url:
            if not re.fullmatch(r"(?:[A-Za-z0-9-]+\.)+[A-Za-z0-9-]+(?::443)?(?:[/?#].*)?", url):
                continue
            url = "https://" + url
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.port not in {None, 80, 443}:
                continue
            if "." not in parsed.hostname:
                continue
            url = urldefrag(url)[0]
        except ValueError:
            continue
        if url not in urls:
            urls.append(url)
    return urls


def _choose_urls(row: dict, fields: tuple[str, ...]) -> str:
    # A resolved official website/careers value takes precedence over the
    # less precise source-linked candidate. Never fall back to source_url.
    for field in fields:
        urls = split_source_urls(row.get(field))
        if urls:
            return " | ".join(urls)
    return ""


def load_registry(path: Path) -> list[dict]:
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if "company" not in (reader.fieldnames or []):
            raise ValueError("Registry TSV requires a company column")
        rows = []
        for row in reader:
            if None in row:
                raise ValueError(f"Registry TSV has extra fields at line {reader.line_num}")
            r = {key: (value or "").strip() for key, value in row.items()}
            if not r.get("company"):
                raise ValueError(f"Registry TSV has an empty company at line {reader.line_num}")
            r["website"] = _choose_urls(r, ("website", "source_website", "source_linked_website"))
            r["careers_urls"] = _choose_urls(r, ("careers_urls", "career_urls", "careers_url", "career_url"))
            r["priority"] = r.get("priority") or "9"
            rows.append(r)
        return rows
