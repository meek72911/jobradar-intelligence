"""Run routes: thin HTTP layer over the generic graph runner.

Default submit executor uses the real adapter dispatch + shared receipt writer
(SUBMIT_FN override exists for tests/alternate executors).
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException

from ..core.auth import current_user_id, require_user
from ..core.logging import log
from ..core.supabase import single_or_none, supabase
from ..lib.graph_runner import RunnerFailed, cancel_run, create_run, execute_run

router = APIRouter()

# Integrator wires: async def SUBMIT_FN(*, app, job_url, answers, ctx) -> dict
# returning a node-result dict {"status": "ok"|"waiting"|"failed", ...}.
SUBMIT_FN: Optional[Any] = None


def build_submit_nodes(app: dict[str, Any]) -> list[dict[str, Any]]:
    """Build the single-node submit list from the application row."""
    postings = app.get("postings") or {}
    job_url = str(app.get("job_url") or postings.get("url") or "")
    answers = dict(app.get("answers") or app.get("intended_answers_json") or {})

    async def _submit(ctx: dict[str, Any]) -> dict[str, Any]:
        if SUBMIT_FN is not None:
            out = await SUBMIT_FN(app=app, job_url=job_url, answers=answers, ctx=ctx)
            if out is None:
                return {"status": "ok", "state_patch": {}, "detail": {}}
            if isinstance(out, dict) and "status" in out:
                return out
            return {"status": "ok", "state_patch": {}, "detail": {"result": out}}
        # Default executor: real adapter dispatch + shared receipt writer.
        # (Lazy import: keeps routes importable without browser deps at module load.)
        from .submit import dispatch_submit, write_receipt_and_mark

        ats = ((app.get("postings") or {}).get("companies") or {}).get("ats_type", "")
        ok, attempts = await dispatch_submit(ats, job_url, answers, "")
        receipt = write_receipt_and_mark(ctx["sb"], app, ats, ok, attempts)
        return {
            "status": "ok" if ok else "failed",
            "state_patch": {"receipt_id": receipt.get("id")},
            "detail": {"ats": ats, "attempts": attempts},
        }

    return [{"name": "submit", "fn": _submit, "retryable": True, "max_attempts": 2}]


def _load_app_or_404(sb: Any, app_id: str) -> dict[str, Any]:
    from .submit import APPLICATION_SUBMIT_SELECT

    app = single_or_none(
        sb.table("applications").select(APPLICATION_SUBMIT_SELECT).eq("id", app_id)
    )
    if not app:
        raise HTTPException(404, "application not found")
    return app


def _load_run_or_404(sb: Any, run_id: str) -> dict[str, Any]:
    run = single_or_none(sb.table("workflow_runs").select("*").eq("id", run_id))
    if not run:
        raise HTTPException(404, "run not found")
    return run


@router.post("/runs/submit/{app_id}")
async def submit_run(
    app_id: str, uid: str = Depends(current_user_id)
) -> dict[str, Any]:
    sb = supabase()
    app = _load_app_or_404(sb, app_id)
    require_user(app["user_id"], uid)
    if app.get("approval_state") != "approved":
        raise HTTPException(
            403, "approval gate: application must be approved before submit"
        )
    from .submit import find_success_receipt, posting_expired

    prior = None
    if posting_expired(app):
        prior = find_success_receipt(sb, app_id)
        if prior is None:
            raise HTTPException(409, "posting expired")
    run = await create_run(
        sb,
        graph="submit_application",
        version="v1",
        user_id=app["user_id"],
        ref_type="application",
        ref_id=app_id,
    )
    if run.get("duplicate"):
        receipts = (
            sb.table("receipts").select("*").eq("application_id", app_id).execute().data
            or []
        )
        return {
            "run_id": run["id"],
            "status": run.get("status"),
            "duplicate": True,
            "receipt_note": "existing SUCCEEDED run; lookup receipts by application_id",
            "receipts": receipts,
        }
    # Canonical duplicate rule: receipts are the enforcement point. A prior ok
    # receipt for this application stops the run before any browser launches.
    prior = prior or find_success_receipt(sb, app_id)
    if prior:
        return {
            "run_id": run["id"],
            "status": run.get("status"),
            "duplicate": True,
            "receipt": prior,
        }
    try:
        await execute_run(sb, run, build_submit_nodes(app), context={"sb": sb})
    except RunnerFailed as e:
        log.warning(f"submit run {run.get('id')} failed: {e}")
    return {"run_id": run["id"], "status": run.get("status")}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, uid: str = Depends(current_user_id)) -> dict[str, Any]:
    sb = supabase()
    run = _load_run_or_404(sb, run_id)
    require_user(run["user_id"], uid)
    traces = (
        sb.table("node_traces")
        .select("*")
        .eq("run_id", run_id)
        .order("started_at")
        .execute()
        .data
        or []
    )
    return {"run": run, "traces": traces}


@router.post("/runs/{run_id}/cancel")
async def cancel_endpoint(
    run_id: str, uid: str = Depends(current_user_id)
) -> dict[str, Any]:
    sb = supabase()
    run = _load_run_or_404(sb, run_id)
    require_user(run["user_id"], uid)
    try:
        updated = await cancel_run(sb, run_id, uid)
    except LookupError as e:
        msg = str(e).lower()
        if "mismatch" in msg or "ownership" in msg:
            raise HTTPException(403, "cross-user access denied")
        raise HTTPException(404, "run not found")
    return {"run_id": updated["id"], "status": updated.get("status")}
