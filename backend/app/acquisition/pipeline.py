"""Acquisition pipeline: source -> router -> cheapest reliable provider ->
normalize -> verify -> dedupe -> changes. Opt-in orchestration over the
provider/router/normalize/verify/dedupe pieces; existing pollers untouched."""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

from ..lib.fetch_cache import FetchCache
from .budgets import BudgetExceeded, CrawlBudget
from .canonical_url import normalize as normalize_url
from .changes import diff_jobs
from .dedupe import group_duplicates, merge_group, plan_inserts
from .normalize import normalize_job
from .profiles import from_rows, pick_method, record_outcome
from .providers import (
    ATSProvider,
    BrowserProvider,
    ExternalProvider,
    HttpProvider,
    SitemapProvider,
    StructuredDataProvider,
)
from .router import estimate_cost
from .verify import verify_job

PROVIDERS = {
    "ats": ATSProvider(),
    "http": HttpProvider(),
    "sitemap": SitemapProvider(),
    "structured": StructuredDataProvider(),
    "browser": BrowserProvider(),
    "external": ExternalProvider(),
}

VERDICT_ORDER = {"VALID": 3, "PARTIALLY_VALID": 2, "UNCERTAIN": 1, "INVALID": 0}


async def acquire_source(
    *,
    source: dict,
    client: Any,
    budget: Optional[CrawlBudget] = None,
    cache: Optional[FetchCache] = None,
    company_lookup: Optional[Callable[[str], Optional[str]]] = None,
    known: Optional[dict[str, dict]] = None,
    freshness_urgent: bool = False,
    started_monotonic: Optional[float] = None,
) -> dict:
    """Run one source end-to-end. Returns jobs + insert plan + events + diagnostics."""

    budget = budget or CrawlBudget()
    cache = cache or FetchCache()
    known = known or {}
    t0 = started_monotonic if started_monotonic is not None else time.monotonic()
    profile = from_rows(source)
    methods = pick_method(profile, freshness_urgent=freshness_urgent)
    cost = estimate_cost(methods)
    tried: list[str] = []
    collected: list[dict] = []
    events: list[dict] = []

    for method in methods:
        if method == "human":
            events.append(
                {
                    "type": "HUMAN_REQUESTED",
                    "detail": "all automated methods exhausted or paused",
                }
            )
            break
        if not budget.elapsed_ok(t0, time.monotonic()):
            events.append({"type": "BUDGET_STOP", "detail": "duration exceeded"})
            break
        provider = PROVIDERS[method]
        url = source.get("source_url", "")
        try:
            budget.consume(
                pages=1,
                browser=1 if method == "browser" else 0,
                cost=provider.cost_per_page,
            )
        except BudgetExceeded as e:
            events.append({"type": "BUDGET_STOP", "detail": f"{e.limit} exceeded"})
            break
        cached_body = cache.get(url) if method in ("http", "structured") else None
        t1 = time.monotonic()
        try:
            if cached_body is not None:
                res = {
                    "provider": method,
                    "source_url": url,
                    "final_url": url,
                    "status": "ok",
                    "content_type": "text/html",
                    "retrieved_at": "",
                    "content": cached_body,
                    "structured_data": [],
                    "discovered_urls": [],
                    "metadata": {},
                    "evidence": {},
                    "diagnostics": {
                        "latency_ms": 0,
                        "requests": 0,
                        "bytes": 0,
                        "cached": True,
                    },
                }
            else:
                kw: dict[str, Any] = {}
                if method == "ats":
                    kw = {
                        "ats_type": source.get("ats_type", "unknown"),
                        "board": source.get("board_id") or url,
                    }
                res = await provider.fetch(url, client=client, **kw)
        except Exception as e:  # provider failure is data, recorded below
            res = {
                "provider": method,
                "source_url": url,
                "final_url": url,
                "status": "failed",
                "content_type": "",
                "retrieved_at": "",
                "content": "",
                "structured_data": [],
                "discovered_urls": [],
                "metadata": {},
                "evidence": {},
                "diagnostics": {"error": f"{type(e).__name__}: {e}"},
            }
        tried.append(method)
        latency_ms = int((time.monotonic() - t1) * 1000)
        if res.get("status") != "ok":
            record_outcome(profile, ok=False, latency_ms=latency_ms, method=method)
            events.append(
                {
                    "type": "METHOD_FAILED",
                    "detail": f"{method}: {(res.get('diagnostics') or {}).get('error', 'unknown')}",
                }
            )
            continue
        if method in ("http", "structured") and res.get("content"):
            cache.put(url, res["content"])
        record_outcome(
            profile,
            ok=True,
            latency_ms=latency_ms,
            method=method,
            escalated_to_browser=(method == "browser"),
        )
        for raw in res.get("structured_data") or []:
            kind = source.get("ats_type", "unknown") if method == "ats" else method
            payload = raw.get("raw", raw) if isinstance(raw, dict) else raw
            norm = normalize_job(
                payload if isinstance(payload, dict) else {},
                origin={
                    "kind": kind,
                    "payload": payload,
                    "source_url": res.get("final_url", url),
                },
            )
            job, provenance = norm["job"], norm["provenance"]
            job["evidence"] = {
                **(job.get("evidence") or {}),
                "pipeline_provenance": provenance,
            }
            job["canonical_url"] = normalize_url(
                job.get("canonical_url") or job.get("application_url") or url, url
            )
            verdict = verify_job(job)
            if verdict["verdict"] == "INVALID":
                events.append(
                    {
                        "type": "JOB_REJECTED",
                        "detail": "; ".join(
                            c["reason"] for c in verdict["checks"] if not c["ok"]
                        ),
                    }
                )
                continue
            job["verification"] = {
                "VALID": "UNCERTAIN",  # structural validity is not live application verification
                "PARTIALLY_VALID": "UNCERTAIN",
            }.get(verdict["verdict"], "UNCERTAIN")
            job["confidence"] = verdict["confidence"]
            collected.append(job)
        if collected:
            break  # cheapest reliable method won; don't spend further

    groups = group_duplicates(collected)
    canonicals = []
    for g in groups:
        merged = merge_group(g["members"])
        first = g["members"][0]
        merged["verification"] = first.get("verification", "UNCERTAIN")
        merged["confidence"] = first.get("confidence", 0.0)
        key = g["key"]
        if key in known:
            d = diff_jobs(known[key], merged)
            for ev in d["events"]:
                events.append(
                    {
                        "type": ev["type"],
                        "detail": ev.get("detail", ""),
                        "fields": ev.get("fields", {}),
                    }
                )
            merged = {
                **known[key],
                **{k: v for k, v in merged.items() if v not in (None, "", [], {})},
            }
        else:
            events.append({"type": "JOB_CREATED", "detail": merged.get("title", "")})
        canonicals.append(merged)
    plan = plan_inserts(
        [{"key": g["key"], "members": g["members"]} for g in groups],
        sb=None,
        company_lookup=company_lookup,
    )
    return {
        "jobs": canonicals,
        "inserts": plan,
        "events": events,
        "methods_tried": tried,
        "cost": cost,
    }
