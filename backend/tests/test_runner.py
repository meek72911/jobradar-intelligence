"""Generic graph runner + runs routes (MiniDB, no network)."""

from __future__ import annotations

from typing import Any, Optional

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.routes.runs as runs_mod
from app.lib.graph_runner import RunnerFailed, cancel_run, create_run, execute_run
from tests.support import MiniDB


def make_db(seed: Optional[dict[str, Any]] = None) -> MiniDB:
    db = MiniDB(seed=seed or {})
    db.tables.setdefault("workflow_runs", [])
    db.tables.setdefault("node_traces", [])
    db.tables.setdefault("receipts", [])
    db.tables.setdefault("applications", [])
    return db


async def _instant(*a: Any, **k: Any) -> None:
    return None


def _ok(name: str, patch: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    async def fn(ctx: dict[str, Any]) -> dict[str, Any]:
        return {"status": "ok", "state_patch": dict(patch or {}), "detail": {}}

    return {"name": name, "fn": fn, "retryable": False}


async def test_create_run_duplicate() -> None:
    db = make_db()
    r1 = await create_run(
        db,
        graph="submit_application",
        version="v1",
        user_id="u",
        ref_type="application",
        ref_id="a1",
    )
    assert r1["status"] == "queued"
    db.table("workflow_runs").eq("id", r1["id"]).update(
        {"status": "SUCCEEDED"}
    ).execute()
    r2 = await create_run(
        db,
        graph="submit_application",
        version="v1",
        user_id="u",
        ref_type="application",
        ref_id="a1",
    )
    assert r2["id"] == r1["id"]
    assert r2.get("duplicate") is True
    assert len(db.tables["workflow_runs"]) == 1


async def test_execute_happy_path() -> None:
    db = make_db()
    run = await create_run(
        db,
        graph="g",
        version="v1",
        user_id="u",
        ref_type="application",
        ref_id="a1",
    )
    nodes = [_ok("n1", {"a": 1}), _ok("n2", {"b": 2}), _ok("n3", {"c": 3})]
    out = await execute_run(db, run, nodes, sleep=_instant)
    assert out["status"] == "SUCCEEDED"
    assert out["node"] == "n3"
    assert out["state_json"] == {"a": 1, "b": 2, "c": 3}
    traces = db.tables["node_traces"]
    assert [t["node"] for t in traces] == ["n1", "n2", "n3"]
    assert all(t["status"] == "ok" for t in traces)
    assert all(t["attempt"] == 1 for t in traces)


async def test_execute_resume() -> None:
    db = make_db()
    run = await create_run(
        db, graph="g", version="v1", user_id="u", ref_type="application", ref_id="a1"
    )
    db.table("workflow_runs").eq("id", run["id"]).update(
        {"node": "n2", "status": "running", "state_json": {"a": 1, "b": 2}}
    ).execute()
    fresh = (
        db.table("workflow_runs")
        .select("*")
        .eq("id", run["id"])
        .single()
        .execute()
        .data
    )
    calls: list[str] = []

    def _mk(tag: str) -> dict[str, Any]:
        async def fn(ctx: dict[str, Any]) -> dict[str, Any]:
            calls.append(tag)
            return {"status": "ok", "state_patch": {tag: 1}, "detail": {}}

        return {"name": tag, "fn": fn, "retryable": False}

    nodes = [_mk("n1"), _mk("n2"), _mk("n3")]
    out = await execute_run(db, fresh, nodes, sleep=_instant)
    assert calls == ["n3"]
    assert out["node"] == "n3"
    assert out["status"] == "SUCCEEDED"


async def test_retry_then_success() -> None:
    db = make_db()
    run = await create_run(
        db, graph="g", version="v1", user_id="u", ref_type="application", ref_id="a1"
    )
    calls: list[int] = []

    async def flaky(ctx: dict[str, Any]) -> dict[str, Any]:
        calls.append(1)
        if len(calls) < 2:
            raise RuntimeError("boom")
        return {"status": "ok", "state_patch": {"done": True}, "detail": {}}

    out = await execute_run(
        db,
        run,
        [{"name": "flaky", "fn": flaky, "retryable": True, "max_attempts": 2}],
        sleep=_instant,
    )
    assert out["status"] == "SUCCEEDED"
    assert len(calls) == 2
    oks = [t for t in db.tables["node_traces"] if t["status"] == "ok"]
    assert len(oks) == 1 and oks[0]["attempt"] == 2


async def test_exhaustion_failed() -> None:
    db = make_db()
    run = await create_run(
        db, graph="g", version="v1", user_id="u", ref_type="application", ref_id="a1"
    )

    async def always(ctx: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("down")

    with pytest.raises(RunnerFailed):
        await execute_run(
            db,
            run,
            [{"name": "bad", "fn": always, "retryable": True, "max_attempts": 2}],
            sleep=_instant,
        )
    assert run["status"] == "FAILED"
    assert "down" in str(run.get("error") or "")


async def test_cancel_mid_run() -> None:
    db = make_db()
    run = await create_run(
        db, graph="g", version="v1", user_id="u", ref_type="application", ref_id="a1"
    )
    calls: list[str] = []

    async def n1(ctx: dict[str, Any]) -> dict[str, Any]:
        calls.append("n1")
        await cancel_run(db, run["id"], "u")
        return {"status": "ok", "state_patch": {}, "detail": {}}

    async def n2(ctx: dict[str, Any]) -> dict[str, Any]:
        calls.append("n2")
        return {"status": "ok", "state_patch": {}, "detail": {}}

    out = await execute_run(
        db,
        run,
        [
            {"name": "n1", "fn": n1, "retryable": False},
            {"name": "n2", "fn": n2, "retryable": False},
        ],
        sleep=_instant,
    )
    assert calls == ["n1"]
    assert out["status"] == "CANCELLED"


async def test_waiting_node() -> None:
    db = make_db()
    run = await create_run(
        db, graph="g", version="v1", user_id="u", ref_type="application", ref_id="a1"
    )

    async def waiter(ctx: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "waiting",
            "state_patch": {"step": 1},
            "detail": {"reason": "need user"},
        }

    async def never(ctx: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("should not run")

    out = await execute_run(
        db,
        run,
        [
            {"name": "w", "fn": waiter, "retryable": False},
            {"name": "next", "fn": never, "retryable": False},
        ],
        sleep=_instant,
    )
    assert out["status"] == "WAITING_FOR_USER"
    assert out["state_json"].get("step") == 1


async def test_cancel_ownership_mismatch() -> None:
    db = make_db()
    run = await create_run(
        db, graph="g", version="v1", user_id="u", ref_type="application", ref_id="a1"
    )
    with pytest.raises(LookupError):
        await cancel_run(db, run["id"], "intruder")


def _submit_db(approval: str = "approved", user: str = "u") -> MiniDB:
    return make_db(
        seed={
            "applications": [
                {
                    "id": "a1",
                    "user_id": user,
                    "approval_state": approval,
                    "job_url": "https://x",
                    "intended_answers_json": {},
                }
            ],
            "workflow_runs": [],
            "node_traces": [],
            "receipts": [],
        }
    )


def _client(db: MiniDB) -> TestClient:
    runs_mod.supabase = lambda: db  # type: ignore[assignment]
    test_app = FastAPI()
    test_app.include_router(runs_mod.router)
    return TestClient(test_app, raise_server_exceptions=False)


def test_routes_unauthenticated_401() -> None:
    c = _client(_submit_db())
    assert c.post("/runs/submit/a1", json={}).status_code == 401
    assert c.get("/runs/whatever").status_code == 401
    assert c.post("/runs/whatever/cancel").status_code == 401


def test_routes_cross_user_403() -> None:
    c = _client(_submit_db(user="u"))
    r = c.post(
        "/runs/submit/a1", json={}, headers={"Authorization": "Bearer dev:intruder"}
    )
    assert r.status_code == 403


def test_routes_unapproved_403() -> None:
    c = _client(_submit_db(approval="pending"))
    r = c.post("/runs/submit/a1", json={}, headers={"Authorization": "Bearer dev:u"})
    assert r.status_code == 403


def test_routes_duplicate_no_submit_call() -> None:
    db = _submit_db()
    db.tables["workflow_runs"].append(
        {
            "id": "run-1",
            "graph": "submit_application",
            "version": "v1",
            "user_id": "u",
            "ref_type": "application",
            "ref_id": "a1",
            "status": "SUCCEEDED",
            "node": "submit",
            "state_json": {},
            "error": None,
        }
    )

    async def boom(**k: Any) -> dict[str, Any]:
        raise AssertionError("SUBMIT_FN must not be called on duplicate")

    runs_mod.SUBMIT_FN = boom  # type: ignore[assignment]
    try:
        c = _client(db)
        r = c.post(
            "/runs/submit/a1", json={}, headers={"Authorization": "Bearer dev:u"}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["run_id"] == "run-1"
        assert body.get("duplicate") is True
        assert len(db.tables["workflow_runs"]) == 1
    finally:
        runs_mod.SUBMIT_FN = None  # type: ignore[assignment]
