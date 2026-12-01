"""URL canonicalization and domain helpers. Stdlib only."""
from __future__ import annotations
import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, urljoin

_TRACK = ("utm_", "fbclid", "gclid", "msclkid", "_ga", "mc_", "ref")
_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu"}
_SKIP_EXT = re.compile(r"\.(jpe?g|png|gif|svg|webp|ico|css|js|woff2?|ttf|mp4|mp3|zip|gz|pdf|docx?|xlsx?|pptx?|exe|dmg)$", re.I)


def registrable_domain(host: str) -> str:
    """Heuristic eTLD+1 without a public-suffix list (handles co.in / co.uk style). Documented limitation."""
    h = host.lower().rstrip(".")
    if h.startswith("www."):
        h = h[4:]
    parts = h.split(".")
    if len(parts) <= 2:
        return h
    if len(parts[-1]) == 2 and parts[-2] in _SECOND_LEVEL and len(parts) >= 3:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def canonicalize(url: str, base: str | None = None) -> str | None:
    if base:
        url = urljoin(base, url)
    try:
        sp = urlsplit(url.strip())
    except ValueError:
        return None
    if sp.scheme not in ("http", "https") or not sp.hostname:
        return None
    host = sp.hostname.lower().rstrip(".")
    port = sp.port
    netloc = host if port in (None, 80, 443) else f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", sp.path or "/")
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    q = sorted((k, v) for k, v in parse_qsl(sp.query, keep_blank_values=False)
               if not any(k.lower().startswith(t) for t in _TRACK))
    return urlunsplit((sp.scheme, netloc, path, urlencode(q), ""))


def is_crawlable_path(url: str) -> bool:
    return not _SKIP_EXT.search(urlsplit(url).path)


def same_site(a: str, b: str) -> bool:
    return registrable_domain(urlsplit(a).hostname or "") == registrable_domain(urlsplit(b).hostname or "")
