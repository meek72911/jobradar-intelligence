"""Canonical job-URL normalization (DISCOVERY slice).

normalize(): lowercase scheme+host, drop default ports, strip trailing slash
(except root), drop tracking params while keeping job-identifying params,
sort remaining params, resolve relative URLs against an optional base.
same_job_url(): equality via normalize().
Stdlib only.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

_TRACKING_EXACT = frozenset(
    {"fbclid", "gclid", "msclkid", "_ga", "ref", "source", "srs"}
)

# Param-name fragments that mark a job-identifying parameter.
_KEEP_SUBSTRINGS = ("job", "req", "posting", "position", "opening", "id")

# Values that look like opaque job identifiers (not free text).
_ID_VALUE_RE = re.compile(r"[A-Za-z0-9_.\-~]+")


def _looks_like_identifier(value: str) -> bool:
    v = (value or "").strip()
    return bool(v) and len(v) <= 128 and bool(_ID_VALUE_RE.fullmatch(v))


def _is_keep_param(name: str, value: str) -> bool:
    nl = (name or "").lower()
    if nl.startswith("lever-"):
        return _looks_like_identifier(value)
    return any(s in nl for s in _KEEP_SUBSTRINGS) and _looks_like_identifier(value)


def _is_tracking_param(name: str) -> bool:
    nl = (name or "").lower()
    return nl in _TRACKING_EXACT or nl.startswith("utm_")


def normalize(url: str, base: str = "") -> str:
    """Normalize a job URL to canonical form."""
    if not url or not str(url).strip():
        return ""
    u = str(url).strip()
    if base:
        u = urljoin(base, u)
    elif "://" not in u and not u.startswith("//"):
        # Bare host like "acme.com/jobs" -> assume https.
        if re.match(r"^[A-Za-z0-9_.\-]+(\.[A-Za-z]{2,})?([:/?#]|$)", u):
            u = "https://" + u.lstrip("/")
        else:
            # Unresolvable relative reference: normalize path/query only.
            return _normalize_relative(u)
    elif u.startswith("//"):
        u = "https:" + u
    try:
        parts = urlparse(u)
    except ValueError:
        return ""
    scheme = (parts.scheme or "https").lower()
    host = (parts.hostname or "").lower()
    if not host:
        return ""
    if ":" in host and not host.startswith("["):
        host = "[" + host + "]"
    try:
        port = parts.port
    except ValueError:
        port = None
    default_port = {"http": 80, "https": 443}.get(scheme)
    netloc = host
    if port is not None and port != default_port:
        netloc = f"{host}:{port}"
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    kept: list[tuple[str, str]] = []
    try:
        pairs = parse_qsl(parts.query, keep_blank_values=True)
    except ValueError:
        pairs = []
    for name, value in pairs:
        if not str(value or "").strip():
            continue  # empty values are noise
        if _is_tracking_param(name):
            continue  # explicit tracking denylist always wins
        # Everything else is kept with ORIGINAL case (gh_jid != gh_JID on
        # case-sensitive backends); sort case-insensitively for stability.
        kept.append((name, value))
    kept.sort(key=lambda kv: (kv[0].lower(), kv[1]))
    query = urlencode(kept, doseq=True)
    return urlunparse((scheme, netloc, path, "", query, ""))


def _normalize_relative(u: str) -> str:
    try:
        parts = urlparse(u)
    except ValueError:
        return u
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    kept: list[tuple[str, str]] = []
    try:
        pairs = parse_qsl(parts.query, keep_blank_values=True)
    except ValueError:
        pairs = []
    for name, value in pairs:
        if not str(value or "").strip():
            continue
        if _is_tracking_param(name):
            continue  # explicit tracking denylist always wins
        kept.append((name.lower(), value))
    kept.sort(key=lambda kv: (kv[0], kv[1]))
    query = urlencode(kept, doseq=True)
    out = path
    if query:
        out += "?" + query
    return out


def same_job_url(a: str, b: str, base: str = "") -> bool:
    """True when two URLs normalize to the same canonical job URL."""
    return normalize(a, base=base) == normalize(b, base=base)
