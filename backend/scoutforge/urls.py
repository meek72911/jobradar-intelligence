"""URL canonicalization and domain helpers. Stdlib only."""
from __future__ import annotations
import ipaddress
import re
import idna
from publicsuffixlist import PublicSuffixList
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, urljoin

_TRACK = ("utm_", "fbclid", "gclid", "msclkid", "_ga", "mc_", "ref")
_SKIP_EXT = re.compile(r"\.(jpe?g|png|gif|svg|webp|ico|css|js|woff2?|ttf|mp4|mp3|zip|gz|pdf|docx?|xlsx?|pptx?|exe|dmg)$", re.I)
_PSL = PublicSuffixList()     # Mozilla Public Suffix List, ICANN + private sections (github.io, herokuapp.com, ...)
_LABEL = re.compile(r"^[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?$")


def normalize_host(host: str) -> str:
    """Lowercase, strip port/brackets/trailing dot, IDNA -> ASCII punycode. '' when malformed."""
    h = (host or "").strip().lower().rstrip(".")
    if h.startswith("[") and "]" in h:
        h = h[1:h.index("]")]
    elif h.count(":") == 1:
        h = h.split(":")[0]
    if not h or len(h) > 253 or any(c.isspace() or c in "/\\@?#" for c in h):
        return ""
    try:
        ipaddress.ip_address(h)
        return h
    except ValueError:
        pass
    try:
        h = idna.encode(h, uts46=True).decode("ascii") if not h.isascii() else h
    except idna.IDNAError:
        return ""
    labels = h.split(".")
    return h if all(_LABEL.match(l) for l in labels) else ""


def is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(normalize_host(host))
        return True
    except ValueError:
        return False


def registrable_domain(host: str) -> str:
    """eTLD+1 via the Public Suffix List (private suffixes included). IP literals return themselves; malformed hosts return ''.
    Single source of truth for company identity, same-site checks, dedup and discovery."""
    h = normalize_host(host)
    if not h or is_ip_literal(h):
        return h
    return _PSL.privatesuffix(h) or h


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
    ra, rb = registrable_domain(urlsplit(a).hostname or ""), registrable_domain(urlsplit(b).hostname or "")
    return bool(ra) and ra == rb
