import asyncio
from collections import OrderedDict
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.routes import jobs


@pytest.fixture(autouse=True)
def clean_scan_state(monkeypatch):
    monkeypatch.setattr(jobs, "_scans", OrderedDict())
    monkeypatch.setattr(jobs, "_scan_task", None)
    monkeypatch.setattr(jobs, "_scan_owner", None)
    monkeypatch.setattr(jobs, "_next_scan_at", 0.0)


@pytest.mark.asyncio
async def test_scan_verifies_before_matching_and_preserves_partial_result(monkeypatch):
    discovery = AsyncMock(
        return_value={"status": "partial", "sources_ok": 1, "sources": 2, "jobs": 3}
    )
    monkeypatch.setattr(jobs, "scan_employer_careers", discovery)

    async def match(user_id):
        discovery.assert_awaited_once()
        assert user_id == "owner"
        return {"matched": 2}

    monkeypatch.setattr(jobs, "run_matching", match)
    assert (await jobs.start_job_scan("owner"))["status"] == "running"
    await jobs._scan_task
    result = await jobs.job_scan("owner")
    assert result["status"] == "partial"
    assert result["sources_checked"] == 1
    assert result["jobs_verified"] == 3
    assert result["matches"] == 2
    assert result["finished_at"]
    with pytest.raises(HTTPException) as limited:
        await jobs.start_job_scan("owner")
    assert limited.value.status_code == 429


@pytest.mark.asyncio
async def test_stop_is_owned_and_cancels_in_flight_discovery(monkeypatch):
    entered = asyncio.Event()

    async def discover():
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(jobs, "scan_employer_careers", discover)
    match = AsyncMock()
    monkeypatch.setattr(jobs, "run_matching", match)
    await jobs.start_job_scan("owner")
    await entered.wait()
    assert (await jobs.job_scan("another"))["status"] == "idle"
    assert (await jobs.stop_job_scan("another"))["status"] == "idle"
    with pytest.raises(HTTPException) as busy:
        await jobs.start_job_scan("another")
    assert busy.value.status_code == 409
    assert (await jobs.stop_job_scan("owner"))["status"] == "stopped"
    with pytest.raises(asyncio.CancelledError):
        await jobs._scan_task
    match.assert_not_awaited()


def test_scan_requires_sign_in():
    with TestClient(app) as client:
        for method in ("GET", "POST", "DELETE"):
            assert client.request(method, "/job-scan").status_code == 401
        assert client.get("/job-scan/logs").status_code == 401


@pytest.mark.asyncio
async def test_scheduler_requires_its_own_token_and_only_starts_due_owner(monkeypatch):
    monkeypatch.setattr(jobs.settings, "job_scan_scheduler_token", "worker-test-token")
    db = MagicMock()
    monkeypatch.setattr(jobs, "supabase", lambda: db)
    start = MagicMock()
    monkeypatch.setattr(jobs, "_start_scan", start)

    with pytest.raises(HTTPException) as invalid:
        await jobs.kick_job_scan("not-the-worker-token")
    assert invalid.value.status_code == 401
    db.table.assert_not_called()

    due = db.table.return_value.select.return_value.lte.return_value
    result = due.order.return_value.limit.return_value.execute.return_value
    result.data = []
    assert await jobs.kick_job_scan("worker-test-token") == {"status": "idle"}
    start.assert_not_called()
    result.data = [{"user_id": "due-owner"}]
    assert await jobs.kick_job_scan("worker-test-token") == {"status": "started"}
    start.assert_called_once_with("due-owner")


@pytest.mark.asyncio
async def test_scan_history_queries_the_signed_in_owner_only(monkeypatch):
    monkeypatch.setattr(jobs.settings, "job_scan_scheduler_token", "worker-test-token")
    db = MagicMock()
    monkeypatch.setattr(jobs, "supabase", lambda: db)
    query = db.table.return_value.select.return_value
    query.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = [
        {"report": {"status": "complete", "matches": 1}}
    ]
    assert await jobs.job_scan_logs("current-owner") == [
        {"status": "complete", "matches": 1}
    ]
    query.eq.assert_called_once_with("user_id", "current-owner")
