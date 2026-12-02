"""Lane C discovery tests: status blocks, normalizer traps, harvesters."""

import pytest

import app.workers.discovery as disc
from app.workers.discovery import (
    fetch_greenhouse_questions,
    harvest_form_maps,
    normalize_greenhouse,
    normalize_lever,
)


class Q:
    def __init__(self, data=None):
        self._data = data or []

    def select(self, *a):
        return self

    def eq(self, *a):
        return self

    def execute(self):
        return self

    @property
    def data(self):
        return self._data

    def upsert(self, row, **k):
        rows = row if isinstance(row, list) else [row]
        for r in rows:
            r = dict(r)
            r.setdefault("id", f"row-{len(self._data)}")
            self._data.append(r)
        return self

    def insert(self, row):
        self._data.extend(
            dict(item) for item in (row if isinstance(row, list) else [row])
        )
        return self

    def update(self, row):
        return self

    # version tracking reads latest hash then inserts
    def order(self, *a, **k):
        return self

    def limit(self, *a):
        return self


class FakeSB:
    def __init__(self, companies):
        self.tables = {
            "companies": Q(companies),
            "postings": Q([]),
            "company_form_maps": Q([]),
            "posting_versions": Q([]),
        }

    def table(self, name):
        return self.tables[name]

    def rpc(self, name, params):
        assert name == "reconcile_greenhouse_board"
        assert params["p_board_token"] == "acme"
        return Q(
            [
                {
                    "id": job["ats_job_id"],
                    "ats_job_id": job["ats_job_id"],
                    "previous_hash": None,
                }
                for job in params["p_jobs"]
            ]
        )


class Resp:
    def __init__(self, payload):
        self._p = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


GH_JOBS = {
    "meta": {"total": 1},
    "jobs": [
        {
            "id": 11,
            "title": "AI Eng",
            "location": {"name": "Remote"},
            "absolute_url": "https://u",
            "content": "<p>x</p>",
            "first_published": "2026-09-01T00:00:00Z",
        }
    ],
}
GH_Q = {
    "questions": [{"label": "Name", "fields": []}],
    "location_questions": [],
    "compliance": [],
}


class GHClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, **k):
        assert "content=true" in url or "questions=true" in url, url
        return Resp(GH_Q if "questions=true" in url else GH_JOBS)


async def test_greenhouse_status_block(monkeypatch):
    monkeypatch.setattr(
        disc,
        "supabase",
        lambda: FakeSB([{"id": "c1", "name": "Acme", "ats_board_token": "acme"}]),
    )
    monkeypatch.setattr(disc.httpx, "AsyncClient", GHClient)
    monkeypatch.setattr(disc, "throttle", _no_throttle)
    st = await disc.run_greenhouse_discovery()
    assert st == {
        "ats": "greenhouse",
        "status": "ok",
        "boards": 1,
        "boardsOk": 1,
        "jobsFound": 1,
        "jobsEmitted": 1,
        "errors": [],
    }


async def test_greenhouse_failed_board_marks_failed(monkeypatch):
    class Bad(GHClient):
        async def get(self, url, **k):
            raise ConnectionError("down")

    monkeypatch.setattr(
        disc,
        "supabase",
        lambda: FakeSB([{"id": "c1", "name": "Acme", "ats_board_token": "acme"}]),
    )
    monkeypatch.setattr(disc.httpx, "AsyncClient", Bad)
    monkeypatch.setattr(disc, "throttle", _no_throttle)
    st = await disc.run_greenhouse_discovery()
    assert (
        st["status"] == "failed" and len(st["errors"]) == 1 and st["jobsEmitted"] == 0
    )


async def _no_throttle(*a):
    return None


def test_greenhouse_normalize_prefers_first_published():
    row = normalize_greenhouse(
        "c",
        {
            "id": 1,
            "title": "T",
            "location": {"name": "R"},
            "absolute_url": "u",
            "content": "c",
            "first_published": "2026-09-01",
            "updated_at": "2026-09-09",
        },
    )
    assert row["posted_at"] == "2026-09-01"


def test_lever_epoch_ms_trap():
    row = normalize_lever(
        "c", {"id": "x", "text": "T", "categories": {}, "createdAt": 1756684800000}
    )
    assert row["posted_at"].startswith("2025-08-31") or "2025" in row["posted_at"]


async def test_questions_harvester_shape(monkeypatch):
    monkeypatch.setattr(disc, "throttle", _no_throttle)
    out = await fetch_greenhouse_questions(GHClient(), "acme", "11")
    assert out["questions"][0]["label"] == "Name"


async def test_harvest_writes_form_maps(monkeypatch):
    sb = FakeSB([{"id": "c1", "name": "Acme", "ats_board_token": "acme"}])
    monkeypatch.setattr(disc, "supabase", lambda: sb)
    monkeypatch.setattr(disc.httpx, "AsyncClient", GHClient)
    monkeypatch.setattr(disc, "throttle", _no_throttle)
    out = await harvest_form_maps()
    assert out["harvested"] == 1 and out["errors"] == []
    assert (
        sb.tables["company_form_maps"].data[0]["form_schema_json"]["questions"][0][
            "label"
        ]
        == "Name"
    )


async def test_incomplete_greenhouse_response_cannot_expire_postings(monkeypatch):
    class Incomplete(GHClient):
        async def get(self, url, **kwargs):
            return Resp({"jobs": [], "meta": {"total": 1}})

    class NeverReconcile(FakeSB):
        def rpc(self, name, params):
            pytest.fail("An incomplete response must not be reconciled")

    monkeypatch.setattr(
        disc,
        "supabase",
        lambda: NeverReconcile(
            [
                {"id": "c1", "name": "Acme", "ats_board_token": "acme"},
            ]
        ),
    )
    monkeypatch.setattr(disc.httpx, "AsyncClient", Incomplete)
    monkeypatch.setattr(disc, "throttle", _no_throttle)
    status = await disc.run_greenhouse_discovery()
    assert status["status"] == "failed"
    assert "incomplete Greenhouse board snapshot" in status["errors"][0]
