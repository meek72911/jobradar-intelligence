"""Provider slice of the job-acquisition engine.

Every provider returns an AcquisitionResult dict (never raises on HTTP
failure) so the router/orchestrator can treat all methods uniformly.
Stdlib + httpx-client duck-typing only; no app imports here.
"""

from __future__ import annotations

import datetime
import json
import re
import time
from typing import Any, Optional
from urllib.parse import urljoin

AcquisitionResult = dict[str, Any]

REQUIRED_KEYS = (
    "provider",
    "source_url",
    "final_url",
    "status",
    "content_type",
    "retrieved_at",
    "content",
    "structured_data",
    "discovered_urls",
    "metadata",
    "evidence",
    "diagnostics",
)

USER_AGENT = "Mozilla/5.0 job-agent/1.0"
ACCEPT_LANGUAGE = "en-US"
HTTP_TIMEOUT = 25

BASE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": ACCEPT_LANGUAGE,
    "User-Agent": USER_AGENT,
}

JOB_PATH_RE = re.compile(r"/job[s]?/|/position|/opening|/careers/.+/.+", re.IGNORECASE)
LOC_RE = re.compile(r"<loc>\s*([^<]+?)\s*</loc>", re.IGNORECASE)
LD_JSON_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)
TAG_RE = re.compile(r"<[^>]+>")


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _base_result(provider: str, source_url: str) -> AcquisitionResult:
    return {
        "provider": provider,
        "source_url": source_url,
        "final_url": source_url,
        "status": "failed",
        "content_type": "",
        "retrieved_at": _now_iso(),
        "content": "",
        "structured_data": [],
        "discovered_urls": [],
        "metadata": {},
        "evidence": {},
        "diagnostics": {"latency_ms": 0, "requests": 0, "bytes": 0},
    }


def _resp_text(resp: Any) -> str:
    text = getattr(resp, "text", "")
    if callable(text):
        try:
            text = text()
        except Exception:
            return ""
    return text if isinstance(text, str) else ""


def _resp_bytes(resp: Any, text: str) -> int:
    content = getattr(resp, "content", None)
    if isinstance(content, (bytes, bytearray)):
        return len(content)
    return len((text or "").encode("utf-8"))


def _resp_url(resp: Any, fallback: str) -> str:
    url = getattr(resp, "url", fallback)
    try:
        return str(url)
    except Exception:
        return fallback


def _resp_content_type(resp: Any) -> str:
    headers = getattr(resp, "headers", {}) or {}
    try:
        return headers.get("content-type", "")
    except Exception:
        return ""


def _resp_status(resp: Any) -> int | None:
    code = getattr(resp, "status_code", None)
    return code if isinstance(code, int) else None


def _raise_for_status(resp: Any) -> None:
    fn = getattr(resp, "raise_for_status", None)
    if callable(fn):
        fn()


class BaseProvider:
    """Common interface. Subclasses never raise on HTTP failure."""

    name = "base"
    cost_per_page = 1.0

    async def fetch(self, url: str, *, client: Any, **kw: Any) -> AcquisitionResult:
        raise NotImplementedError


class HttpProvider(BaseProvider):
    name = "http"
    cost_per_page = 1.0

    async def fetch(self, url: str, *, client: Any, **kw: Any) -> AcquisitionResult:
        res = _base_result(self.name, url)
        start = time.monotonic()
        try:
            resp = await client.get(
                url,
                headers=dict(BASE_HEADERS),
                timeout=kw.get("timeout", HTTP_TIMEOUT),
                follow_redirects=True,
            )
            _raise_for_status(resp)
            text = _resp_text(resp)
            res["status"] = "ok"
            res["final_url"] = _resp_url(resp, url)
            res["content_type"] = _resp_content_type(resp)
            res["content"] = text
            code = _resp_status(resp)
            res["metadata"] = {"status_code": code} if code is not None else {}
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 1,
                "bytes": _resp_bytes(resp, text),
            }
        except Exception as e:
            res["status"] = "failed"
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 1,
                "bytes": 0,
                "error": f"{type(e).__name__}: {e}",
            }
        res["retrieved_at"] = _now_iso()
        return res


def parse_sitemap_locs(xml: str, base_url: str = "") -> list[str]:
    """Shared sitemap filter: job-ish leaf paths, query strings dropped."""
    out = []
    for m in LOC_RE.findall(xml or ""):
        u = m.strip()
        if not u:
            continue
        if "?" in u:
            continue
        if JOB_PATH_RE.search(u):
            out.append(urljoin(base_url, u))
    return sorted(set(out))


class SitemapProvider(BaseProvider):
    name = "sitemap"
    cost_per_page = 1.0

    async def fetch(self, url: str, *, client: Any, **kw: Any) -> AcquisitionResult:
        res = _base_result(self.name, url)
        start = time.monotonic()
        try:
            resp = await client.get(
                url,
                headers=dict(BASE_HEADERS),
                timeout=kw.get("timeout", HTTP_TIMEOUT),
                follow_redirects=True,
            )
            _raise_for_status(resp)
            text = _resp_text(resp)
            res["status"] = "ok"
            res["final_url"] = _resp_url(resp, url)
            res["content_type"] = _resp_content_type(resp)
            res["content"] = ""
            res["discovered_urls"] = parse_sitemap_locs(text, base_url=url)
            res["metadata"] = {"loc_count": len(res["discovered_urls"])}
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 1,
                "bytes": _resp_bytes(resp, text),
            }
        except Exception as e:
            res["status"] = "failed"
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 1,
                "bytes": 0,
                "error": f"{type(e).__name__}: {e}",
            }
        res["retrieved_at"] = _now_iso()
        return res


def _normalize_ld_node(node: dict[str, Any]) -> dict[str, Any]:
    org = node.get("hiringOrganization") or {}
    employer = org.get("name", "") if isinstance(org, dict) else ""
    salary = node.get("baseSalary")
    salary_val: Any = None
    if isinstance(salary, dict):
        inner = salary.get("value")
        if isinstance(inner, dict):
            lo = inner.get("minValue")
            hi = inner.get("maxValue")
            if lo is not None or hi is not None:
                salary_val = {"minValue": lo, "maxValue": hi}
            else:
                salary_val = inner.get("value") or inner
        elif inner is not None:
            salary_val = inner
        else:
            salary_val = salary.get("value") or salary
    elif salary is not None:
        salary_val = salary
    desc = TAG_RE.sub(" ", str(node.get("description") or ""))[:4000]
    return {
        "title": node.get("title", ""),
        "employer": employer,
        "datePosted": node.get("datePosted"),
        "salary": salary_val,
        "description": desc,
        "raw": node,
    }


def extract_ld_jobpostings(html: str) -> list[dict[str, Any]]:
    """Local JSON-LD JobPosting parser (stdlib json + regex only)."""
    out: list[dict[str, Any]] = []
    for m in LD_JSON_RE.finditer(html or ""):
        try:
            data = json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph", [item])
            nodes = graph if isinstance(graph, list) else [graph]
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                t = node.get("@type")
                is_job = t == "JobPosting" or (
                    isinstance(t, list) and "JobPosting" in t
                )
                if is_job:
                    out.append(_normalize_ld_node(node))
    return out


class StructuredDataProvider(BaseProvider):
    name = "structured"
    cost_per_page = 2.0

    async def fetch(self, url: str, *, client: Any, **kw: Any) -> AcquisitionResult:
        res = _base_result(self.name, url)
        start = time.monotonic()
        try:
            resp = await client.get(
                url,
                headers=dict(BASE_HEADERS),
                timeout=kw.get("timeout", HTTP_TIMEOUT),
                follow_redirects=True,
            )
            _raise_for_status(resp)
            text = _resp_text(resp)
            blocks = extract_ld_jobpostings(text)
            res["status"] = "ok"
            res["final_url"] = _resp_url(resp, url)
            res["content_type"] = _resp_content_type(resp)
            res["content"] = ""
            res["structured_data"] = blocks
            res["metadata"] = {"blocks": len(blocks)}
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 1,
                "bytes": _resp_bytes(resp, text),
            }
        except Exception as e:
            res["status"] = "failed"
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 1,
                "bytes": 0,
                "error": f"{type(e).__name__}: {e}",
            }
        res["retrieved_at"] = _now_iso()
        return res


def _map_greenhouse(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"title": j.get("title", ""), "url": j.get("absolute_url", ""), "raw": j}
        for j in jobs
        if isinstance(j, dict)
    ]


def _map_lever(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"title": j.get("text", ""), "url": j.get("hostedUrl", ""), "raw": j}
        for j in jobs
        if isinstance(j, dict)
    ]


def _map_ashby(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"title": j.get("title", ""), "url": j.get("jobUrl", ""), "raw": j}
        for j in jobs
        if isinstance(j, dict)
    ]


def _map_workday(
    jobs: list[dict[str, Any]], host: str, site: str
) -> list[dict[str, Any]]:
    out = []
    for s in jobs:
        if not isinstance(s, dict):
            continue
        title = s.get("title", "")
        path = s.get("externalPath", "")
        if path and not str(path).startswith("http"):
            url = f"https://{host}/en-US/{site}{path}"
        else:
            url = str(path or "")
        out.append({"title": title, "url": url, "raw": s})
    return out


class ATSProvider(BaseProvider):
    name = "ats"
    cost_per_page = 1.0

    async def fetch(self, url: str, *, client: Any, **kw: Any) -> AcquisitionResult:
        ats_type = kw.get("ats_type", kw.get("ats", ""))
        board = kw.get(
            "board", kw.get("token", kw.get("token_or_board", kw.get("slug")))
        )
        if board is None and url and "://" not in url:
            board = url
        ats = str(ats_type or "").lower()
        res = _base_result(self.name, url)
        start = time.monotonic()
        try:
            if not ats or ats in ("unknown", "none"):
                raise ValueError("unknown ats_type")
            if board is None or board == "":
                raise ValueError("missing board/token")
            jobs: list[dict[str, Any]] = []
            endpoint = url
            if ats == "greenhouse":
                endpoint = (
                    f"https://boards-api.greenhouse.io/v1/boards/"
                    f"{board}/jobs?content=true"
                )
                resp = await client.get(endpoint, timeout=30)
                _raise_for_status(resp)
                data = resp.json()
                jobs = data.get("jobs", []) if isinstance(data, dict) else []
                mapped = _map_greenhouse(jobs)
            elif ats == "lever":
                endpoint = (
                    f"https://api.lever.co/v0/postings/{board}?mode=json&limit=200"
                )
                resp = await client.get(endpoint, timeout=30)
                _raise_for_status(resp)
                data = resp.json()
                if isinstance(data, list):
                    jobs = data
                elif isinstance(data, dict):
                    jobs = data.get("data", [])
                else:
                    jobs = []
                mapped = _map_lever(jobs)
            elif ats == "ashby":
                endpoint = f"https://api.ashbyhq.com/posting-api/job-board/{board}"
                resp = await client.get(endpoint, timeout=30)
                _raise_for_status(resp)
                data = resp.json()
                jobs = data.get("jobs", []) if isinstance(data, dict) else []
                mapped = _map_ashby(jobs)
            elif ats == "workday":
                if isinstance(board, dict):
                    host = board.get("host", "")
                    tenant = board.get("tenant", "")
                    site = board.get("site", "")
                elif isinstance(board, (list, tuple)) and len(board) == 3:
                    host, tenant, site = board[0], board[1], board[2]
                else:
                    raise ValueError("workday board must be (host, tenant, site)")
                endpoint = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
                resp = await client.post(
                    endpoint, json={"limit": 20, "offset": 0}, timeout=30
                )
                _raise_for_status(resp)
                data = resp.json()
                if isinstance(data, dict):
                    jobs = data.get("jobPostings", data.get("jobs", []))
                else:
                    jobs = []
                mapped = _map_workday(jobs, str(host), str(site))
            else:
                raise ValueError(f"unsupported ats_type: {ats_type}")
            res["status"] = "ok"
            res["final_url"] = endpoint
            res["content_type"] = "application/json"
            res["structured_data"] = mapped
            res["metadata"] = {"ats_type": ats, "jobs": len(mapped)}
            raw_bytes = len(json.dumps(jobs).encode("utf-8"))
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 1,
                "bytes": raw_bytes,
            }
        except Exception as e:
            res["status"] = "failed"
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 1,
                "bytes": 0,
                "error": f"{type(e).__name__}: {e}",
            }
        res["retrieved_at"] = _now_iso()
        return res


class BrowserProvider(BaseProvider):
    name = "browser"
    cost_per_page = 50.0

    async def fetch(self, url: str, *, client: Any, **kw: Any) -> AcquisitionResult:
        res = _base_result(self.name, url)
        res["status"] = "failed"
        res["diagnostics"] = {
            "latency_ms": 0,
            "requests": 0,
            "bytes": 0,
            "reason": "browser-escalation-point",
            "needs": "playwright session",
        }
        res["retrieved_at"] = _now_iso()
        return res


class ExternalProvider(BaseProvider):
    name = "external"
    cost_per_page = 200.0

    def __init__(self, config: Optional[dict[str, Any]] = None):
        self.config = dict(config) if config else {"enabled": False, "endpoint": None}

    async def fetch(self, url: str, *, client: Any, **kw: Any) -> AcquisitionResult:
        res = _base_result(self.name, url)
        enabled = bool(self.config.get("enabled"))
        endpoint = self.config.get("endpoint")
        if not enabled:
            res["status"] = "failed"
            res["diagnostics"] = {
                "latency_ms": 0,
                "requests": 0,
                "bytes": 0,
                "reason": "external-disabled",
            }
            res["retrieved_at"] = _now_iso()
            return res
        start = time.monotonic()
        try:
            if not endpoint:
                raise ValueError("external endpoint not configured")
            resp = await client.get(endpoint, timeout=30)
            _raise_for_status(resp)
            text = _resp_text(resp)
            res["status"] = "ok"
            res["final_url"] = _resp_url(resp, str(endpoint))
            res["content_type"] = _resp_content_type(resp)
            res["content"] = text
            res["metadata"] = {"endpoint": str(endpoint)}
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 1,
                "bytes": _resp_bytes(resp, text),
            }
        except Exception as e:
            res["status"] = "failed"
            res["diagnostics"] = {
                "latency_ms": int((time.monotonic() - start) * 1000),
                "requests": 0 if not endpoint else 1,
                "bytes": 0,
                "error": f"{type(e).__name__}: {e}",
            }
        res["retrieved_at"] = _now_iso()
        return res
