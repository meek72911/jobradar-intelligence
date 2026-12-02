"""One-shot Greenhouse refresh for cron: python -m app.workers.refresh --user-id UUID."""

from __future__ import annotations

import argparse
import asyncio
import json
from uuid import UUID

from ..core.config import settings
from .discovery import run_greenhouse_discovery
from .matching import run_matching


async def refresh(user_id: str) -> dict:
    outcome = {"user_id": user_id, "source": "greenhouse"}
    if not (settings.supabase_url.strip() and settings.supabase_service_key.strip()):
        return {**outcome, "status": "configuration_error"}

    try:
        report = await run_greenhouse_discovery()
    except Exception as exc:
        return {**outcome, "status": "discovery_failed", "error": type(exc).__name__}
    if not isinstance(report, dict):
        return {**outcome, "status": "discovery_failed"}

    source_status = report.get("status")
    boards, boards_ok = report.get("boards"), report.get("boardsOk")
    outcome.update(discovery_status=source_status, boards=boards, boards_ok=boards_ok)
    if source_status == "ok" and boards == boards_ok == 0 and not report.get("errors"):
        return {**outcome, "status": "no_boards"}
    if (
        source_status != "ok"
        or type(boards) is not int
        or boards <= 0
        or boards_ok != boards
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
    args = parser.parse_args(argv)
    outcome = asyncio.run(refresh(str(args.user_id)))
    print(json.dumps(outcome), flush=True)
    return 0 if outcome["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
