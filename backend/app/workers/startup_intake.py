"""Review first-party startup evidence or register approved Greenhouse boards.

Dry-run: python -m app.workers.startup_intake
Register: python -m app.workers.startup_intake --apply --expect-supabase-url URL
Then run the existing app.workers.refresh Greenhouse importer; intake writes no jobs.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

from ..core.config import settings
from ..core.supabase import supabase

MANIFEST = Path(__file__).with_name("startup_allowlist.json")
TIERS = ("pune", "india", "global")
BOARD_RECHECK_DAYS = 30
FUNDING_FRESH_DAYS = 365
GREENHOUSE_HOSTS = {"job-boards.greenhouse.io", "boards.greenhouse.io"}


def _https(value: str):
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", parts.hostname)
        or parts.netloc != parts.hostname
    ):
        raise ValueError("expected a public HTTPS source URL")
    return parts


def _host(value: str) -> str:
    return (_https(value).hostname or "").removeprefix("www.")


def _date(value: str, as_of: date) -> date:
    parsed = date.fromisoformat(value)
    if parsed > as_of:
        raise ValueError("evidence date cannot be in the future")
    return parsed


def _board(row: dict, as_of: date) -> tuple[dict | None, str]:
    entry = row.get("board")
    if not entry:
        return None, "no_approved_board"
    token, ats = entry["token"], entry["ats"]
    board = _https(entry["url"])
    ownership = _https(entry["owner_page"])
    example = _https(entry["ownership_link"])
    direct_job = bool(re.fullmatch(rf"/{re.escape(token)}/jobs/[0-9]+/?", example.path))
    embedded_board = (
        example.hostname == "boards.greenhouse.io"
        and example.path == "/embed/job_board/js"
        and example.query == f"for={token}"
    )
    if (
        ats != "greenhouse"
        or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", token)
        or board.hostname not in GREENHOUSE_HOSTS
        or board.path.rstrip("/") != f"/{token}"
        or board.query
        or board.fragment
        or example.hostname not in GREENHOUSE_HOSTS
        or not (direct_job or embedded_board)
        or ownership.hostname is None
        or _host(entry["owner_page"]) != _host(row["careers_url"])
    ):
        raise ValueError("board ownership proof must link the exact Greenhouse board")
    checked = _date(entry["checked_on"], as_of)
    if (as_of - checked).days > BOARD_RECHECK_DAYS:
        return None, "board_ownership_needs_recheck"
    return entry, "ready"


def plan_startups(rows: list[dict], as_of: date) -> list[dict]:
    seen_domains: set[str] = set()
    seen_names: set[str] = set()
    seen_boards: set[str] = set()
    out = []
    for row in rows:
        name, tier = row["name"], row["tier"]
        if not isinstance(name, str) or not name.strip() or tier not in TIERS:
            raise ValueError("expected a company name and a recognized geography tier")
        domain = _host(row["website"])
        if (
            _host(row["careers_url"]) != domain
            or _host(row["location_source"]) != domain
            or domain in seen_domains
            or name.casefold() in seen_names
        ):
            raise ValueError(
                "duplicate company or company-owned careers/location page missing"
            )
        seen_domains.add(domain)
        seen_names.add(name.casefold())

        signal = row["signal"]
        _https(signal["source"])
        _date(signal["checked_on"], as_of)
        if signal["type"] == "funding_announcement":
            value = _date(signal["value"], as_of)
            recent = (as_of - value).days <= FUNDING_FRESH_DAYS
        elif signal["type"] == "founded":
            year = int(signal["value"])
            if (
                not re.fullmatch(r"[0-9]{4}", signal["value"])
                or not 1800 <= year <= as_of.year
            ):
                raise ValueError("expected a valid founded year")
            recent = year >= as_of.year - 1
        else:
            raise ValueError("unknown startup signal")

        approved, board_state = _board(row, as_of)
        if row.get("board"):
            token = row["board"]["token"]
            if token in seen_boards:
                raise ValueError("duplicate Greenhouse board")
            seen_boards.add(token)
        out.append(
            {
                **row,
                "domain": domain,
                "recent_signal": recent,
                "board_state": board_state,
                "register": approved is not None,
            }
        )
    return sorted(
        out,
        key=lambda row: (
            TIERS.index(row["tier"]),
            not row["recent_signal"],
            row["name"].casefold(),
        ),
    )


def register_boards(db, plan: list[dict]) -> list[dict]:
    """Insert approved board references without replacing existing companies."""
    results = []
    for candidate in plan:
        name = candidate["name"]
        result = {"name": name, "status": candidate["board_state"]}
        if candidate["register"]:
            token = candidate["board"]["token"]
            identity = str(
                uuid5(NAMESPACE_URL, f"jobradar:startup-intake:{candidate['domain']}")
            )
            columns = "id,name,ats_type,ats_board_token"
            by_board = (
                db.table("companies")
                .select(columns)
                .eq("ats_type", "greenhouse")
                .eq("ats_board_token", token)
                .limit(2)
                .execute()
                .data
                or []
            )
            by_name = (
                db.table("companies")
                .select(columns)
                .eq("name", name)
                .limit(2)
                .execute()
                .data
                or []
            )
            if len(by_board) == 1 and (
                by_board[0]["name"].casefold() == name.casefold()
                and all(r["id"] == by_board[0]["id"] for r in by_name)
            ):
                result["status"] = "already_registered"
            elif by_board or by_name:
                result["status"] = "identity_conflict"
            else:
                signal = candidate["signal"]
                row = {
                    "id": identity,
                    "name": name,
                    "careers_url": candidate["careers_url"],
                    "ats_type": "greenhouse",
                    "ats_board_token": token,
                    "source": "startup-intake",
                }
                if signal["type"] == "funding_announcement":
                    row["funding_date"] = signal["value"]
                inserted = (
                    db.table("companies")
                    .upsert(row, on_conflict="id", ignore_duplicates=True)
                    .execute()
                    .data
                    or []
                )
                result["status"] = "registered" if inserted else "identity_conflict"
        results.append(result)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expect-supabase-url")
    args = parser.parse_args(argv)
    if args.apply and (
        not args.expect_supabase_url
        or settings.supabase_url.rstrip("/") != args.expect_supabase_url.rstrip("/")
        or not settings.supabase_service_key.strip()
    ):
        parser.error(
            "--apply requires an exact configured Supabase URL and service key"
        )
    if args.expect_supabase_url and not args.apply:
        parser.error("--expect-supabase-url requires --apply")
    plan = plan_startups(
        json.loads(MANIFEST.read_text(encoding="utf-8")),
        datetime.now(timezone.utc).date(),
    )
    if args.apply:
        results = register_boards(supabase(), plan)
        print(json.dumps({"mode": "apply", "results": results}, indent=2))
        return int(any(r["status"] == "identity_conflict" for r in results))
    print(json.dumps({"mode": "dry-run", "candidates": plan}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
