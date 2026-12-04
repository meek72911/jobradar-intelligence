import asyncio
from collections import OrderedDict
from unittest.mock import AsyncMock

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
