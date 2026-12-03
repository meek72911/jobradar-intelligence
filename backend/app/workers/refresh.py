"""Refresh approved employer-direct careers sources and match one explicit profile."""

from __future__ import annotations

import argparse
import asyncio
import json
from uuid import UUID

from ..core.config import settings
from .direct_careers import run_direct_careers_discovery
from .matching import run_matching


async def refresh(user_id: str) -> dict:
    outcome = {"user_id": user_id, "source": "direct-careers"}
    if not (settings.supabase_url.strip() and settings.supabase_service_key.strip()):
        return {**outcome, "status": "configuration_error"}

    try:
        report = await run_direct_careers_discovery(apply=True)
    except Exception as exc:
        return {**outcome, "status": "discovery_failed", "error": type(exc).__name__}
    if not isinstance(report, dict):
        return {**outcome, "status": "discovery_failed"}

    source_status = report.get("status")
    sources, sources_ok = report.get("sources"), report.get("sources_ok")
    outcome.update(
        discovery_status=source_status, sources=sources, sources_ok=sources_ok
    )
    if (
        source_status == "ok"
        and sources == sources_ok == 0
        and not report.get("errors")
    ):
        return {**outcome, "status": "no_sources"}
    if (
        source_status != "ok"
        or type(sources) is not int
        or sources <= 0
        or sources_ok != sources
        or report.get("errors")
    ):
        return {**outcome, "status": "discovery_failed"}

    try:
        matched = (await run_matching(user_id)).get("matched")
    except Exception as exc:
        return {**outcome, "status": "matching_failed", "error": type(exc).__name__}
    if type(matched) is not int or matched < 0:
        return {**outcome, "status": "matching_failed"}
    return {**outcome, "status": "ok", "matched": matched}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", type=UUID, required=True)
    parser.add_argument("--expect-supabase-url", required=True)
    args = parser.parse_args(argv)
    if settings.supabase_url and args.expect_supabase_url.rstrip(
        "/"
    ) != settings.supabase_url.rstrip("/"):
        parser.error("expected URL does not match the configured Supabase project")
    outcome = asyncio.run(refresh(str(args.user_id)))
    print(json.dumps(outcome), flush=True)
    return 0 if outcome["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
