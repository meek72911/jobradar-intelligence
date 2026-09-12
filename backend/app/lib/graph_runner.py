"""Generic graph runner: framework-agnostic durable execution over workflow_runs.

Tables (Supabase / MiniDB doubles):
  workflow_runs: id, graph, version, user_id, ref_type, ref_id,
                 status, node (last COMPLETED node name), state_json, error
  node_traces:   id, run_id, node, status, attempt, detail, started_at

No BullMQ import here (runtime wiring comes later); no network calls.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from ..core.logging import log

TERMINAL = {"SUCCEEDED", "FAILED", "CANCELLED"}
WAITING = {"WAITING_FOR_USER", "WAITING_FOR_EVENT"}


class RunnerFailed(Exception):
    """Raised when a node exhausts retries or fails without recovery."""


def _ensure_tables(sb: Any) -> None:
    if hasattr(sb, "tables"):
        sb.tables.setdefault("workflow_runs", [])
        sb.tables.setdefault("node_traces", [])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fetch_run(sb: Any, run_id: str) -> Optional[dict[str, Any]]:
    _ensure_tables(sb)
    data = (
        sb.table("workflow_runs").select("*").eq("id", run_id).single().execute().data
    )
    if isinstance(data, list):
        return data[0] if data else None
    return data


def _apply_update(
    sb: Any, table: str, patch: dict[str, Any], filters: dict[str, Any]
) -> Any:
    # MiniDB applies update() to already-filtered rows, so filter first there.
    # Real Supabase uses update().eq() chaining; both end up equivalent.
    if hasattr(sb, "tables"):
        q = sb.table(table)
        for k, v in filters.items():
            q = q.eq(k, v)
        return q.update(patch).execute()
    q = sb.table(table).update(patch)
    for k, v in filters.items():
        q = q.eq(k, v)
    return q.execute()


def _persist_run(sb: Any, run: dict[str, Any], patch: dict[str, Any]) -> None:
    run.update(patch)
    _apply_update(sb, "workflow_runs", patch, {"id": run["id"]})


def _insert_trace(
    sb: Any,
    run_id: str,
    node: str,
    status: str,
    attempt: int,
    detail: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    _ensure_tables(sb)
    row = {
        "run_id": run_id,
        "node": node,
        "status": status,
        "attempt": attempt,
        "detail": dict(detail or {}),
        "started_at": _now_iso(),
    }
    res = sb.table("node_traces").insert(row).execute().data
    if isinstance(res, list):
        return res[0] if res else row
    if isinstance(res, dict):
        return res
    return row


def _fmt_error(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"


async def create_run(
    sb: Any,
    *,
    graph: str,
    version: str,
    user_id: str,
    ref_type: str,
    ref_id: str,
    state: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Insert a queued workflow_runs row, or return the existing SUCCEEDED run.

    Idempotent-friendly: if a run with the same (graph, ref_type, ref_id)
    already reached SUCCEEDED, return it with ``duplicate: True``.
    """
    _ensure_tables(sb)
    existing = (
        sb.table("workflow_runs")
        .select("*")
        .eq("graph", graph)
        .eq("ref_type", ref_type)
        .eq("ref_id", ref_id)
        .execute()
        .data
        or []
    )
    if isinstance(existing, dict):
        existing = [existing]
    for row in existing:
        if isinstance(row, dict) and row.get("status") == "SUCCEEDED":
            out = dict(row)
            out["duplicate"] = True
            return out
    new_row = {
        "graph": graph,
        "version": version,
        "user_id": user_id,
        "ref_type": ref_type,
        "ref_id": ref_id,
        "status": "queued",
        "node": None,
        "state_json": dict(state or {}),
        "error": None,
    }
    res = sb.table("workflow_runs").insert(new_row).execute().data
    if isinstance(res, list):
        inserted = res[0] if res else new_row
    elif isinstance(res, dict):
        inserted = res
    else:
        inserted = new_row
    return dict(inserted)


async def execute_run(
    sb: Any,
    run: dict[str, Any],
    nodes: list[dict[str, Any]],
    *,
    context: Optional[dict[str, Any]] = None,
    sleep: Callable[..., Any] = asyncio.sleep,
) -> dict[str, Any]:
    """Execute ordered nodes with resume, retry, cancel, and persistence.

    nodes: ordered list of {name, fn, retryable: bool, max_attempts=2}.
    ctx passed to each fn: {**context, "run": run, "state": state}.
    fn contract: async def fn(ctx) -> {"status": ok|waiting|failed,
        "state_patch": {...}, "detail": {...}, "next": optional}.
    """
    _ensure_tables(sb)
    if context is None:
        context = {}
    if run.get("status") in TERMINAL:
        return run
    state: dict[str, Any] = dict(run.get("state_json") or {})

    last = run.get("node")
    start = 0
    if last:
        for i, n in enumerate(nodes):
            if n.get("name") == last:
                start = i + 1
                break

    for idx in range(start, len(nodes)):
        node = nodes[idx]
        name = str(node.get("name"))
        if run.get("status") == "CANCELLED":
            return run
        fresh = _fetch_run(sb, run.get("id"))
        if fresh is not None and fresh.get("status") == "CANCELLED":
            run["status"] = "CANCELLED"
            return run

        _persist_run(sb, run, {"status": "running"})

        retryable = bool(node.get("retryable", False))
        try:
            max_attempts = int(node.get("max_attempts", 2))
        except (TypeError, ValueError):
            max_attempts = 2
        max_attempts = max(max_attempts, 1)
        fn = node.get("fn")

        ctx: dict[str, Any] = dict(context)
        ctx["run"] = run
        ctx["state"] = state

        attempt = 0
        while True:
            attempt += 1
            try:
                result = await fn(ctx)
            except Exception as exc:
                if retryable and attempt < max_attempts:
                    _insert_trace(
                        sb,
                        run_id=run.get("id"),
                        node=name,
                        status="retry",
                        attempt=attempt,
                        detail={"error": _fmt_error(exc)},
                    )
                    delay = min(0.01, 0.001 * (2 ** (attempt - 1)))
                    try:
                        await sleep(delay)
                    except Exception as sleep_exc:
                        log.debug(f"runner sleep interrupted: {sleep_exc}")
                    ctx["state"] = state
                    continue
                err = _fmt_error(exc)
                _insert_trace(
                    sb,
                    run_id=run.get("id"),
                    node=name,
                    status="failed",
                    attempt=attempt,
                    detail={"error": err},
                )
                _persist_run(
                    sb,
                    run,
                    {"status": "FAILED", "error": err, "state_json": dict(state)},
                )
                log.error(f"graph_runner node={name} failed attempt={attempt}: {err}")
                raise RunnerFailed(err) from exc

            if result is None:
                result = {"status": "ok"}
            if not isinstance(result, dict):
                result = {"status": "ok", "detail": {"result": result}}
            status = str(result.get("status", "ok")).lower()
            patch = result.get("state_patch") or {}
            detail = result.get("detail") or {}
            if not isinstance(patch, dict):
                patch = {}
            if not isinstance(detail, dict):
                detail = {"value": detail}

            # A concurrent cancel during fn() wins over this node's output.
            fresh2 = _fetch_run(sb, run.get("id"))
            if fresh2 is not None and fresh2.get("status") == "CANCELLED":
                run["status"] = "CANCELLED"
                return run
            if run.get("status") == "CANCELLED":
                return run

            if status == "ok":
                if patch:
                    state.update(patch)
                _persist_run(
                    sb,
                    run,
                    {"node": name, "state_json": dict(state), "status": "running"},
                )
                _insert_trace(
                    sb,
                    run_id=run.get("id"),
                    node=name,
                    status="ok",
                    attempt=attempt,
                    detail=detail,
                )
                ctx["state"] = state
                break
            elif status == "waiting":
                if patch:
                    state.update(patch)
                _persist_run(
                    sb,
                    run,
                    {
                        "node": name,
                        "state_json": dict(state),
                        "status": "WAITING_FOR_USER",
                    },
                )
                _insert_trace(
                    sb,
                    run_id=run.get("id"),
                    node=name,
                    status="waiting",
                    attempt=attempt,
                    detail=detail,
                )
                run["status"] = "WAITING_FOR_USER"
                return run
            elif status == "failed":
                if patch:
                    state.update(patch)
                err = str(detail.get("error") or detail or "node failed")
                _persist_run(
                    sb,
                    run,
                    {
                        "node": name,
                        "state_json": dict(state),
                        "status": "FAILED",
                        "error": err,
                    },
                )
                _insert_trace(
                    sb,
                    run_id=run.get("id"),
                    node=name,
                    status="failed",
                    attempt=attempt,
                    detail=detail,
                )
                run["status"] = "FAILED"
                return run
            else:
                err = f"unknown node status: {result.get('status')}"
                _insert_trace(
                    sb,
                    run_id=run.get("id"),
                    node=name,
                    status="failed",
                    attempt=attempt,
                    detail={"error": err},
                )
                _persist_run(
                    sb,
                    run,
                    {"status": "FAILED", "error": err, "state_json": dict(state)},
                )
                raise RunnerFailed(err)

    if run.get("status") not in TERMINAL and run.get("status") != "WAITING_FOR_USER":
        # Covers empty remainder (resume past end) and normal completion.
        if run.get("status") == "CANCELLED":
            return run
        _persist_run(sb, run, {"status": "SUCCEEDED"})
    return run


async def cancel_run(sb: Any, run_id: str, user_id: str) -> dict[str, Any]:
    """Set status CANCELLED only if not terminal; ownership-checked.

    Raises LookupError on missing run or user_id mismatch (caller maps to
    403/404). The update itself is filtered to the single run id.
    """
    _ensure_tables(sb)
    row = _fetch_run(sb, run_id)
    if row is None:
        raise LookupError(f"run not found: {run_id}")
    if row.get("user_id") != user_id:
        raise LookupError(f"ownership mismatch for run {run_id}")
    if row.get("status") in TERMINAL:
        return row
    patch = {"status": "CANCELLED"}
    _apply_update(sb, "workflow_runs", patch, {"id": run_id})
    row["status"] = "CANCELLED"
    return row
