"""Phase 5 live evidence: ONE real board per ATS via public read-only APIs.
Respectful: single-digit requests per ATS, timeouts, failures recorded honestly.
Writes research/evals/ats_live_boards.md. Run from backend/ so `app` imports.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx


async def check_greenhouse() -> dict:
    from app.workers.discovery import fetch_greenhouse_board

    out: dict = {"ats": "greenhouse"}
    async with httpx.AsyncClient(timeout=25) as c:
        for token in ("greenhouse", "anthropic", "dune"):
            try:
                t0 = time.monotonic()
                jobs = await fetch_greenhouse_board(c, token)
                out.update(
                    board=token,
                    jobs=len(jobs),
                    sample=[j.get("title") for j in jobs[:3]],
                    latency_s=round(time.monotonic() - t0, 1),
                    error=None,
                )
                return out
            except Exception as e:
                out.update(board=token, error=f"{type(e).__name__}: {e}")
                await asyncio.sleep(2)
    return out


async def check_lever() -> dict:
    from app.workers.discovery import fetch_lever_board

    out: dict = {"ats": "lever", "board": "leverdemo"}
    async with httpx.AsyncClient(timeout=25) as c:
        try:
            t0 = time.monotonic()
            jobs = await fetch_lever_board(c, "leverdemo")
            out.update(
                jobs=len(jobs),
                sample=[j.get("text") for j in jobs[:3]],
                latency_s=round(time.monotonic() - t0, 1),
                error=None,
            )
        except Exception as e:
            out.update(jobs=0, error=f"{type(e).__name__}: {e}")
    return out


async def check_ashby() -> dict:
    from app.adapters.ashby import fetch_ashby_board

    out: dict = {"ats": "ashby", "board": "ashby"}
    async with httpx.AsyncClient(timeout=25) as c:
        try:
            t0 = time.monotonic()
            jobs = await fetch_ashby_board(c, "ashby")
            out.update(
                jobs=len(jobs),
                sample=[j.get("title") for j in jobs[:3]],
                latency_s=round(time.monotonic() - t0, 1),
                error=None,
            )
        except Exception as e:
            out.update(jobs=0, error=f"{type(e).__name__}: {e}")
    return out


async def check_workday() -> dict:
    from app.workers.workday_discovery import fetch_board

    out: dict = {
        "ats": "workday",
        "board": "nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite",
    }
    board = {
        "host": "nvidia.wd5.myworkdayjobs.com",
        "tenant": "nvidia",
        "site": "NVIDIAExternalCareerSite",
    }
    async with httpx.AsyncClient(timeout=25) as c:
        try:
            t0 = time.monotonic()
            stubs, complete = await fetch_board(c, board)
            out.update(
                jobs=len(stubs),
                complete=complete,
                sample=[s.get("title") for s in stubs[:3]],
                latency_s=round(time.monotonic() - t0, 1),
                error=None,
                note="sampled first page only (tenant has ~2000 roles)",
            )
        except Exception as e:
            out.update(jobs=0, error=f"{type(e).__name__}: {e}")
    return out


def _write_text(path: str, text: str) -> None:
    with open(path, "w") as f:
        f.write(text)


def report(results: list[dict]) -> str:
    lines = [
        "# Live Board Evidence (Phase 5)",
        "",
        "_One real public board per ATS. Read-only GETs/POSTs to the ATS's own",
        "public endpoints. No auth, no writes._",
        "",
    ]
    for r in results:
        lines += [f"## {r['ats']} — `{r.get('board')}`"]
        if r.get("error") and not r.get("jobs"):
            lines += [f"- FAILED: {r['error']}", ""]
            continue
        lines += [
            f"- jobs seen: {r.get('jobs')}",
            f"- latency: {r.get('latency_s')}s",
            f"- sample: {r.get('sample')}",
        ]
        if r.get("note"):
            lines.append(f"- note: {r['note']}")
        if r.get("error"):
            lines.append(f"- warning: {r['error']}")
        lines.append("")
    return "\n".join(lines)


async def main() -> None:
    results = []
    for check in (check_greenhouse, check_lever, check_ashby, check_workday):
        results.append(await check())
        await asyncio.sleep(2)  # politeness gap between ATSes
    out = os.path.join(os.getcwd(), "..", "research", "evals", "ats_live_boards.md")
    await asyncio.to_thread(_write_text, out, report(results) + "\n")
    print(report(results))


if __name__ == "__main__":
    asyncio.run(main())
