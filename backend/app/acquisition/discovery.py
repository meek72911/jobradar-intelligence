"""Source discovery + crawl gating (DISCOVERY slice).

- parse_robots(): User-agent '*' group only, plus global Sitemap lines.
- discover_source(): <=5 requests (robots.txt, homepage, /careers, /jobs,
  /sitemap.xml); never raises, failures land in result["errors"].
- score_url(): 0..1 relevance for a candidate URL.
- should_crawl(): score threshold + seen-set + budget flags.
Stdlib only; the HTTP client is duck-typed (httpx.AsyncClient compatible).
"""

from __future__ import annotations

import re
from contextlib import suppress
from html import unescape
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

from app.acquisition.canonical_url import normalize as _normalize_url
from app.lib.canonical import detect_ats

_CAREER_PATH_RE = re.compile(
    r"career|jobs?/|job-|opening|position|posting|hiring|vacan|apply|"
    r"requisition|greenhouse|lever|ashby|workday|smartrecruiters|workable",
    re.IGNORECASE,
)
_POSTING_PATH_RE = re.compile(
    r"/(jobs?|position|opening|posting|vacanc|requisition|apply)(/|$|-|_)",
    re.IGNORECASE,
)
_ATS_HOST_RE = re.compile(
    r"greenhouse|lever\.co|ashby|myworkdayjobs|smartrecruiters|workable|"
    r"recruitee|bamboohr|jobvite|breezy",
    re.IGNORECASE,
)
_HREF_RE = re.compile(
    r'href\s*=\s*"([^"]+)"|href\s*=\s*\'([^\']+)\'',
    re.IGNORECASE,
)
_LINK_TAG_RE = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
_RSS_TYPE_RE = re.compile(r"rss|atom", re.IGNORECASE)
_SITEMAP_LOC_RE = re.compile(r"<loc>\s*([^<]+?)\s*</loc>", re.IGNORECASE)
_NEGATIVE_RE = re.compile(
    r"blog|press|news|investor|about|contact|legal|privacy|terms|help|"
    r"support|docs|status|login|signup|pricing|signup|signin",
    re.IGNORECASE,
)
_ASSET_RE = re.compile(
    r"\.(png|jpe?g|gif|svg|ico|css|js|pdf|woff2?|mp4|zip)(\?|#|$)",
    re.IGNORECASE,
)
_JOB_QUERY_RE = re.compile(
    r"gh_jid|job[-_]?id|posting|requisition|\breq\b|lever-|ashby",
    re.IGNORECASE,
)
_ANCHOR_JOB_RE = re.compile(
    r"job|career|opening|hiring|apply|position|posting", re.IGNORECASE
)

_MAX_REQUESTS = 5
_MAX_CAREERS_URLS = 25
_MAX_JOB_HINTS = 50


def parse_robots(txt: Optional[str]) -> dict[str, Any]:
    """Parse robots.txt (User-agent '*' group only + global Sitemap lines)."""
    result: dict[str, Any] = {
        "disallows": [],
        "allows": [],
        "crawl_delay": None,
        "sitemaps": [],
    }
    if not txt or not str(txt).strip():
        return result
    groups: list[dict[str, Any]] = []
    agents: Optional[list[str]] = None
    rules: Optional[dict[str, Any]] = None

    def _close_group() -> None:
        nonlocal agents, rules
        if agents:
            groups.append(
                {
                    "agents": agents,
                    "allows": rules["allows"] if rules else [],
                    "disallows": rules["disallows"] if rules else [],
                    "crawl_delay": rules["crawl_delay"] if rules else None,
                }
            )
        agents, rules = None, None

    for raw in str(txt).splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        field, _, value = line.partition(":")
        field = field.strip().lower()
        value = value.strip()
        if field == "user-agent":
            agent = value.split("#", 1)[0].strip().lower()
            if rules is not None:
                _close_group()  # previous group already had rules
                agents = [agent]
            elif agents is None:
                agents = [agent]
            else:
                agents.append(agent)
        elif field in ("disallow", "allow", "crawl-delay"):
            if agents is None:
                continue  # rule outside any group: ignore
            if rules is None:
                rules = {"allows": [], "disallows": [], "crawl_delay": None}
            clean = value.split("#", 1)[0].strip()
            if field == "crawl-delay":
                try:
                    rules["crawl_delay"] = float(clean.split()[0])
                except (ValueError, IndexError):
                    continue
            elif not clean:
                continue  # empty Disallow/Allow = no restriction
            elif field == "disallow":
                rules["disallows"].append(clean)
            else:
                rules["allows"].append(clean)
        elif field == "sitemap":
            loc = value.strip()
            if loc and loc not in result["sitemaps"]:
                result["sitemaps"].append(loc)
    _close_group()
    for group in groups:
        if "*" in group["agents"]:
            for key in ("disallows", "allows"):
                for rule in group[key]:
                    if rule not in result[key]:
                        result[key].append(rule)
            if result["crawl_delay"] is None and group["crawl_delay"] is not None:
                result["crawl_delay"] = group["crawl_delay"]
    return result


def _looks_career(url: str) -> bool:
    try:
        parts = urlparse(url)
    except ValueError:
        return False
    if _ATS_HOST_RE.search(parts.netloc or ""):
        return True
    target = (parts.path or "") + "?" + (parts.query or "")
    return bool(_CAREER_PATH_RE.search(target))


def _looks_posting(url: str) -> bool:
    try:
        parts = urlparse(url)
    except ValueError:
        return False
    if _ATS_HOST_RE.search(parts.netloc or "") and (parts.path or "") not in (
        "",
        "/",
    ):
        return True
    if _POSTING_PATH_RE.search(parts.path or ""):
        return True
    return bool(_JOB_QUERY_RE.search(parts.query or ""))


def _extract_hrefs(html: str, page_url: str) -> list[str]:
    out: list[str] = []
    seen = set()
    for match in _HREF_RE.finditer(html or ""):
        href = unescape(match.group(1) or match.group(2) or "").strip()
        if not href or href.startswith(
            ("#", "mailto:", "tel:", "javascript:", "data:")
        ):
            continue
        try:
            abs_url = urljoin(page_url, href)
        except ValueError:
            continue
        try:
            scheme = urlparse(abs_url).scheme.lower()
        except ValueError:
            continue
        if scheme not in ("http", "https"):
            continue
        abs_url = abs_url.split("#", 1)[0]
        if abs_url not in seen:
            seen.add(abs_url)
            out.append(abs_url)
    return out


def _extract_rss(html: str, page_url: str) -> list[str]:
    out: list[str] = []
    for tag in _LINK_TAG_RE.findall(html or ""):
        if not _RSS_TYPE_RE.search(tag):
            continue
        m = _HREF_RE.search(tag)
        if not m:
            continue
        href = unescape(m.group(1) or m.group(2) or "").strip()
        if not href:
            continue
        try:
            abs_url = urljoin(page_url, href).split("#", 1)[0]
        except ValueError:
            continue
        if abs_url not in out:
            out.append(abs_url)
    return out


def _history_boost(url: str, history: Any) -> float:
    if not history:
        return 0.0
    try:
        low = str(url).lower()
        try:
            domain = urlparse(low).netloc.lower()
        except ValueError:
            domain = ""
        if isinstance(history, dict):
            for key in (
                "successes",
                "success",
                "wins",
                "good",
                "passed",
                "seen_success",
            ):
                bucket = history.get(key)
                if isinstance(bucket, dict):
                    keys = [str(k).lower() for k in bucket]
                    if low in keys:
                        return 0.2
                    if domain and any(domain in k for k in keys):
                        return 0.1
                elif isinstance(bucket, (set, frozenset, list, tuple)):
                    vals = [str(v).lower() for v in bucket]
                    if low in vals:
                        return 0.2
                    if domain and any(domain in v for v in vals):
                        return 0.1
            for k, v in history.items():
                if str(k).lower() == low and isinstance(v, (int, float)) and v > 0:
                    return 0.2
            return 0.0
        if isinstance(history, (set, frozenset, list, tuple)):
            vals = [str(v).lower() for v in history]
            if low in vals:
                return 0.2
            if domain and any(domain in v or v in domain for v in vals):
                return 0.1
    except Exception:
        return 0.0
    return 0.0


def score_url(
    url: str, *, anchor: str = "", title: str = "", history: Any = None
) -> float:
    """Relevance score 0..1 for a candidate URL."""
    if not url or not str(url).strip():
        return 0.0
    u = str(url).strip()
    low = u.lower()
    try:
        parts = urlparse(u if "://" in u else "https://" + u.lstrip("/"))
    except ValueError:
        return 0.0
    host = (parts.netloc or "").lower()
    path = parts.path or ""
    query = parts.query or ""
    text = "{} {}".format(anchor or "", title or "")
    score = 0.30
    if _ATS_HOST_RE.search(host):
        score += 0.35
    plow = path.lower()
    if "career" in plow or "hiring" in plow:
        score += 0.20
    if re.search(r"jobs?/|opening|position|posting|vacan", plow):
        score += 0.25
    if re.search(r"apply|requisition", plow):
        score += 0.15
    if query and _JOB_QUERY_RE.search(query):
        score += 0.10
    if text.strip() and _ANCHOR_JOB_RE.search(text):
        score += 0.08
    if _NEGATIVE_RE.search(host) or _NEGATIVE_RE.search(path):
        score -= 0.30
    if _ASSET_RE.search(low):
        score -= 0.35
    if (
        "utm_" in low
        or "fbclid" in low
        or "gclid" in low
        or query
        and query.count("&") >= 3
    ):
        score -= 0.10
    score += _history_boost(u, history)
    return round(max(0.0, min(1.0, score)), 3)


def should_crawl(
    url: str, *, budget_state: Optional[dict[str, Any]], seen: Any
) -> tuple[bool, str]:
    """Gate a URL on seen-set, budget flags, then score threshold."""
    with suppress(TypeError):
        if seen and url in seen:
            return (False, "seen")
    with suppress(Exception):
        norm = _normalize_url(url)
        if norm:
            for prior in seen or []:
                if prior == norm:
                    return (False, "seen")
                with suppress(Exception):
                    if _normalize_url(str(prior)) == norm:
                        return (False, "seen")
    budget = budget_state or {}
    if budget.get("paused"):
        return (False, "paused")
    for key in ("remaining", "budget_remaining", "requests_left", "quota_left"):
        if key in budget and budget[key] is not None:
            try:
                if float(budget[key]) <= 0:
                    return (False, "budget_exhausted")
            except (TypeError, ValueError):
                continue
    for used_key, cap_key in (
        ("used", "budget"),
        ("spent", "budget"),
        ("used", "cap"),
        ("spent", "max"),
        ("used", "max"),
    ):
        if used_key in budget and cap_key in budget:
            try:
                if float(budget[used_key]) >= float(budget[cap_key]):
                    return (False, "budget_exhausted")
            except (TypeError, ValueError):
                continue
    try:
        threshold = float(budget.get("min_score", 0.5))
    except (TypeError, ValueError):
        threshold = 0.5
    if score_url(url, history=budget.get("history")) < threshold:
        return (False, "low_score")
    return (True, "ok")


async def discover_source(domain_or_url: str, *, client: Any) -> dict[str, Any]:
    """Discover careers surface for a domain. Never raises."""
    result: dict[str, Any] = {
        "domain": "",
        "careers_urls": [],
        "ats": {"ats_type": "unknown", "board_hint": None},
        "sitemaps": [],
        "rss": [],
        "robots": parse_robots(""),
        "job_hints": [],
        "errors": [],
    }
    try:
        raw = (domain_or_url or "").strip()
        if not raw:
            result["errors"].append("empty domain_or_url")
            return result
        if "://" not in raw:
            raw = "https://" + raw.lstrip("/")
        try:
            parsed = urlparse(raw)
        except ValueError as exc:
            result["errors"].append(f"unparsable url: {exc}")
            return result
        netloc = (parsed.netloc or "").lower()
        if "@" in netloc:
            netloc = netloc.rsplit("@", 1)[1]
        if not netloc:
            result["errors"].append(f"no host in {domain_or_url!r}")
            return result
        result["domain"] = netloc
        scheme = parsed.scheme or "https"
        base = f"{scheme}://{netloc}"
        has_path = bool(parsed.path and parsed.path != "/")
        home_url = raw if has_path else base + "/"
        fetch_urls: list[str] = []
        for candidate in (
            base + "/robots.txt",
            home_url,
            base + "/careers",
            base + "/jobs",
            base + "/sitemap.xml",
        ):
            if candidate not in fetch_urls:
                fetch_urls.append(candidate)
        fetch_urls = fetch_urls[:_MAX_REQUESTS]

        async def _get(target: str) -> Optional[str]:
            try:
                try:
                    resp = await client.get(target, timeout=10.0, follow_redirects=True)
                except TypeError:
                    resp = await client.get(target)
            except Exception as exc:
                result["errors"].append(f"{target}: {exc}")
                return None
            try:
                status = getattr(resp, "status_code", 200)
                if status is None:
                    status = 200
                if not 200 <= int(status) < 300:
                    result["errors"].append(f"{target}: http {status}")
                    return None
                text = getattr(resp, "text", None)
                if text is None:
                    content = getattr(resp, "content", b"")
                    if isinstance(content, bytes):
                        text = content.decode("utf-8", "replace")
                    else:
                        text = str(content)
                return text or ""
            except Exception as exc:
                result["errors"].append(f"{target}: {exc}")
                return None

        pages: dict[str, Optional[str]] = {}
        for target in fetch_urls:
            pages[target] = await _get(target)

        robots_txt = pages.get(base + "/robots.txt") or ""
        result["robots"] = parse_robots(robots_txt)
        for loc in result["robots"]["sitemaps"]:
            if loc not in result["sitemaps"]:
                result["sitemaps"].append(loc)

        sitemap_text = pages.get(base + "/sitemap.xml")
        if sitemap_text:
            if base + "/sitemap.xml" not in result["sitemaps"]:
                result["sitemaps"].append(base + "/sitemap.xml")
            for loc in _SITEMAP_LOC_RE.findall(sitemap_text):
                loc = loc.strip()
                if loc and _looks_posting(loc) and loc not in result["job_hints"]:
                    result["job_hints"].append(loc)
                    if len(result["job_hints"]) >= _MAX_JOB_HINTS:
                        break

        html_pages = [
            (u, pages[u])
            for u in (home_url, base + "/careers", base + "/jobs")
            if pages.get(u)
        ]
        for page_url, html in html_pages:
            for link in _extract_hrefs(html or "", page_url):
                if _looks_career(link):
                    if (
                        link not in result["careers_urls"]
                        and len(result["careers_urls"]) < _MAX_CAREERS_URLS
                    ):
                        result["careers_urls"].append(link)
                    if (
                        _looks_posting(link)
                        and link not in result["job_hints"]
                        and len(result["job_hints"]) < _MAX_JOB_HINTS
                    ):
                        result["job_hints"].append(link)
            for feed in _extract_rss(html or "", page_url):
                if feed not in result["rss"]:
                    result["rss"].append(feed)

        for candidate in result["careers_urls"] + result["job_hints"] + [base + "/"]:
            detected = None
            with suppress(Exception):
                detected = detect_ats(candidate)
            if detected is None:
                continue
            if detected.get("ats_type") not in (None, "unknown"):
                result["ats"] = {
                    "ats_type": detected.get("ats_type"),
                    "board_hint": detected.get("board_hint"),
                }
                break
        return result
    except Exception as exc:
        result["errors"].append(f"discover failed: {exc}")
        return result
