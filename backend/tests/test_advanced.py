"""Advanced level: reliability primitives, singletons, network fetchers, route leftovers."""

import asyncio
import sys

import pytest
from fastapi.testclient import TestClient

import app.adapters.base as base_mod
import app.lib.hn as hn_mod
import app.routes.applications as apps_mod
import app.routes.inbox as inbox_mod
import app.routes.metrics as metrics_mod
import app.routes.referral as referral_mod
import app.workers.discovery as disc_mod
import app.workers.sourcing as src_mod
import app.workers.workday_discovery as wd_mod
from app.lib.retry import FatalError, RetryableError, with_retry
from app.main import app
from tests.support import MiniDB

AUTH = {"Authorization": "Bearer dev:u"}

# ---- retry ----


async def test_retry_succeeds_after_transient(monkeypatch):
    real_sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda *a, **k: real_sleep(0))
    calls = []

    async def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("boom")
        return "ok"

    assert await with_retry(flaky, label="t") == "ok"
    assert len(calls) == 3


async def test_retry_fatal_passes_through():
    async def fatal():
        raise FatalError("nope")

    with pytest.raises(FatalError):
        await with_retry(fatal, label="t")


async def test_retry_exhausts(monkeypatch):
    real_sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda *a, **k: real_sleep(0))

    async def always():
        raise RuntimeError("down")

    with pytest.raises(RetryableError):
        await with_retry(always, max_retries=1, label="t")


# ---- run_with_attempts ----


class _Page:
    pass


class _Ctx:
    async def new_page(self):
        return _Page()


class _Browser:
    async def new_context(self):
        return _Ctx()

    async def close(self):
        pass


class _Chromium:
    async def launch(self, **k):
        return _Browser()


class _PW:
    chromium = _Chromium()


class _CM:
    async def __aenter__(self):
        return _PW()

    async def __aexit__(self, *a):
        return False


class _FakePWMod:
    @staticmethod
    def async_playwright():
        return _CM()


async def test_runner_success(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright.async_api", _FakePWMod)
    seen = []

    async def fn(page, attempts):
        seen.append(page)
        attempts.append("did work")
        return True

    ok, attempts = await base_mod.run_with_attempts("t", fn)
    assert ok is True and attempts == ["did work"] and isinstance(seen[0], _Page)


async def test_runner_failure_recorded(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright.async_api", _FakePWMod)
    real_sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda *a, **k: real_sleep(0))

    async def fn(page, attempts):
        raise RuntimeError("nope")

    ok, attempts = await base_mod.run_with_attempts("t", fn)
    assert ok is False and any("fatal" in a for a in attempts)


async def test_runner_no_playwright(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright.async_api", None)
    ok, attempts = await base_mod.run_with_attempts("t", lambda p, a: True)
    assert ok is False and "not installed" in attempts[0]


# ---- singletons ----


async def _no_throttle(*a):
    return None


def test_supabase_client_cached(monkeypatch):
    import app.core.supabase as m

    m._sb = None
    monkeypatch.setattr(m, "create_client", lambda *a: object())
    assert m.supabase() is m.supabase()
    m._sb = None


def test_redis_client_cached(monkeypatch):
    import redis as redis_mod

    import app.core.redis as m

    m._r = None
    monkeypatch.setattr(redis_mod, "from_url", lambda *a, **k: object())
    assert m.redis_client() is m.redis_client()
    m._r = None


# ---- hn fetch ----


class _HNResp:
    def __init__(self, payload):
        self._p = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


class _HNClient:
    async def get(self, url, params=None):
        if "search" in url:
            return _HNResp({"hits": [{"objectID": "1", "created_at_i": 5}]})
        return _HNResp(
            {
                "children": [
                    {
                        "text": "Acme Corp | AI Engineer | REMOTE\nApply https://acme.co/jobs"
                    },
                    {"text": "lol cats"},
                ]
            }
        )


async def test_hn_fetch_parses_thread():
    out = await hn_mod.fetch_whoishiring(_HNClient())
    assert len(out) == 1 and out[0]["url"] == "https://acme.co/jobs"


async def test_hn_fetch_empty_thread():
    class Empty(_HNClient):
        async def get(self, url, params=None):
            return _HNResp({"hits": []})

    assert await hn_mod.fetch_whoishiring(Empty()) == []


# ---- workday run ----


def _wd_db():
    return MiniDB(
        seed={
            "companies": [
                {
                    "id": "c1",
                    "name": "Nvidia",
                    "ats_type": "workday",
                    "ats_board_token": "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite",
                }
            ]
        }
    )


class _WDClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, json, headers, timeout):
        class R:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "total": 1,
                    "jobPostings": [
                        {
                            "title": "AI Eng",
                            "externalPath": "/job/x_JR1",
                            "locationsText": "Remote",
                        }
                    ],
                }

        return R()


async def test_workday_run_status_block(monkeypatch):
    db = _wd_db()
    monkeypatch.setattr(wd_mod, "supabase", lambda: db)
    monkeypatch.setattr(wd_mod.httpx, "AsyncClient", _WDClient)
    monkeypatch.setattr(wd_mod, "throttle", _no_throttle)
    st = await wd_mod.run_workday_discovery()
    assert st["status"] == "ok" and st["jobsEmitted"] == 1
    assert db.tables["postings"][0]["ats_job_id"] == "x_JR1"


async def test_workday_run_skips_unresolvable(monkeypatch):
    db = MiniDB(
        seed={
            "companies": [
                {
                    "id": "c9",
                    "name": "Nope",
                    "ats_type": "workday",
                    "ats_board_token": "not-a-url",
                }
            ]
        }
    )
    monkeypatch.setattr(wd_mod, "supabase", lambda: db)
    monkeypatch.setattr(wd_mod, "discover_board", lambda *a, **k: None)
    st = await wd_mod.run_workday_discovery()
    assert st["status"] == "failed" and st["jobsEmitted"] == 0


# ---- sourcing run ----


async def test_sourcing_run_filters_and_stores(monkeypatch):
    db = MiniDB()
    monkeypatch.setattr(src_mod, "supabase", lambda: db)

    async def fake_yc(client, batch):
        return [
            {
                "name": "Tiny",
                "team_size": 20,
                "ats_type": "unknown",
                "careers_url": "u",
            },
            {
                "name": "Giant",
                "team_size": 9000,
                "ats_type": "unknown",
                "careers_url": "u",
            },
        ]

    monkeypatch.setattr(src_mod, "fetch_yc_batch", fake_yc)
    out = await src_mod.run_sourcing(["W26"])
    assert out == {"found": 2, "kept": 1}
    assert db.tables["companies"][0]["name"] == "Tiny"


# ---- jobs routes wiring ----


def _route_client(monkeypatch):
    db = MiniDB(
        seed={
            "companies": [
                {
                    "id": "c1",
                    "name": "Acme",
                    "ats_type": "greenhouse",
                    "ats_board_token": "acme",
                },
                {
                    "id": "c2",
                    "name": "Beta",
                    "ats_type": "lever",
                    "ats_board_token": "beta",
                },
            ]
        }
    )
    monkeypatch.setattr(disc_mod, "supabase", lambda: db)

    def reconcile(name, params):
        assert name == "reconcile_greenhouse_board"
        assert params["p_jobs"] == []
        return db.table("postings").select("*")

    db.rpc = reconcile

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"jobs": [], "meta": {"total": 0}}

    class C:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, *a, **k):
            return Resp()

    monkeypatch.setattr(disc_mod.httpx, "AsyncClient", C)
    monkeypatch.setattr(disc_mod, "throttle", _no_throttle)
    return TestClient(app, raise_server_exceptions=False)


def test_legacy_discovery_routes_are_disabled_but_authenticated(monkeypatch):
    c = _route_client(monkeypatch)
    headers = {"Authorization": "Bearer dev:u"}
    for path in ("/discovery/run/greenhouse", "/discovery/run/lever"):
        r = c.post(path, headers=headers)
        assert r.status_code == 410, (path, r.text)
        assert "direct employer" in r.json()["detail"]
    # trigger routes are authenticated since the idempotency slice
    r = c.post("/discovery/run/greenhouse")
    assert r.status_code == 401


# ---- route leftovers ----


def _app_db():
    return MiniDB(
        seed={
            "matches": [
                {
                    "id": "m1",
                    "user_id": "u",
                    "posting_id": "p1",
                    "status": "pending",
                    "postings": {"jd_text": "x"},
                }
            ],
            "resumes": [{"user_id": "u", "source_text": "Senior AI Engineer at Acme"}],
            "receipts": [],
            "status_updates": [],
            "applications": [{"id": "a1", "user_id": "u", "posting_id": "p1"}],
        }
    )


def test_reject_flow_and_404s():
    db = _app_db()
    apps_mod.supabase = lambda: db
    c = TestClient(app, raise_server_exceptions=False)
    assert c.post("/approvals/m1/reject", headers=AUTH).status_code == 200
    assert db.tables["matches"][0]["status"] == "rejected"
    assert c.post("/approvals/nope/reject", headers=AUTH).status_code == 404
    assert (
        c.post("/applications/nope/receipt", json={}, headers=AUTH).status_code == 404
    )
    assert c.get("/matches/nope", headers=AUTH).status_code == 404


def test_inbox_404_and_referral_store():
    db = _app_db()
    inbox_mod.supabase = lambda: db
    referral_mod.supabase = lambda: db
    c = TestClient(app, raise_server_exceptions=False)
    assert (
        c.post(
            "/inbox/parse", json={"application_id": "nope"}, headers=AUTH
        ).status_code
        == 404
    )
    r = c.post(
        "/referrals/scan",
        json={
            "posts": [
                {"posting_id": "p1", "url": "u", "text": "happy to refer engineers!"}
            ]
        },
        headers=AUTH,
    )
    assert r.json() == {"found": 1, "stored": 1}


def test_pretailor_route_without_key():
    import app.workers.tailoring as tailor_worker

    db = _app_db()
    metrics_mod.supabase = lambda: db
    tailor_worker.supabase = lambda: db
    c = TestClient(app, raise_server_exceptions=False)
    r = c.post("/tailoring/pretailor/u", headers=AUTH)
    assert r.status_code == 200 and r.json()["tailored"] == 0


def test_ops_stale_detection():
    from datetime import datetime, timezone

    from app.lib.ops import stale_adapters

    now = datetime(2026, 9, 12, tzinfo=timezone.utc)
    rows = [
        {"ats_type": "greenhouse", "last_successful_run": "2026-09-11T00:00:00+00:00"},
        {"ats_type": "lever", "last_successful_run": "2026-08-01T00:00:00+00:00"},
        {"ats_type": "ashby", "last_successful_run": None},
        {"ats_type": "workday", "last_successful_run": "not-a-date"},
    ]
    stale = stale_adapters(rows, now=now)
    assert {r["ats_type"] for r in stale} == {"lever", "ashby", "workday"}


async def test_throttle_enforces_interval(monkeypatch):
    import app.lib.rate_limit as rl

    monkeypatch.setattr(rl, "MIN_INTERVAL", 0.05)
    rl._last_hit.clear()
    import time

    t0 = time.monotonic()
    await rl.throttle("t.example")
    await rl.throttle("t.example")
    assert time.monotonic() - t0 >= 0.05
    rl._last_hit.clear()
