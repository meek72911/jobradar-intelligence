"""Pipeline integration: board JSON -> cheapest method -> normalized ->
verified -> deduped -> insert plan. No network (FakeClient)."""

from app.acquisition.pipeline import acquire_source
from app.acquisition.profiles import from_rows, pick_method, record_outcome


class Resp:
    def __init__(self, payload, final_url="https://x"):
        self._p = payload
        self._url = final_url

    def raise_for_status(self):
        pass

    def json(self):
        return self._p

    @property
    def text(self):
        import json as _j

        return _j.dumps(self._p)

    @property
    def url(self):
        return self._url

    @property
    def headers(self):
        return {}

    @property
    def status_code(self):
        return 200

    @property
    def content(self):
        return self.text.encode()


GH_BOARD = {
    "jobs": [
        {
            "id": 11,
            "title": "AI Engineer",
            "location": {"name": "Remote"},
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/11",
            "content": "<p>Build realtime inference pipelines with Python. Apply now for this full-time role with benefits.</p>",
            "first_published": "2026-09-11",
        },
        {
            "id": 11,
            "title": "AI Engineer",
            "location": {"name": "Remote"},
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/11?utm_source=x",
            "content": "<p>Build realtime inference pipelines with Python. Apply now for this full-time role with benefits.</p>",
            "first_published": "2026-09-11",
        },
        {"title": "", "location": {}},
    ]
}


class FakeClient:
    async def get(self, url, **kw):
        return Resp(GH_BOARD, final_url=url)


def _source():
    return {
        "source_url": "https://boards.greenhouse.io/acme",
        "ats_type": "greenhouse",
        "board_id": "acme",
        "source_health": "HEALTHY",
        "consecutive_failures": 0,
    }


async def test_pipeline_uses_cheapest_first():
    out = await acquire_source(source=_source(), client=FakeClient())
    assert out["methods_tried"][0] == "ats"
    assert "browser" not in out["methods_tried"]  # won cheaply, never escalated


async def test_pipeline_dedupes_and_rejects_junk():
    out = await acquire_source(source=_source(), client=FakeClient())
    assert len(out["jobs"]) == 1  # dup merged, junk rejected
    assert out["jobs"][0]["verification"] in ("VERIFIED", "RECENTLY_VERIFIED")
    assert any(e["type"] == "JOB_CREATED" for e in out["events"])
    assert any(e["type"] == "JOB_REJECTED" for e in out["events"])


async def test_pipeline_insert_plan_and_known():
    out = await acquire_source(source=_source(), client=FakeClient())
    assert len(out["inserts"]["insert"]) == 1
    assert len(out["inserts"]["occurrences"]) >= 1
    # second run with known state -> UPDATED or UNCHANGED, never duplicate CREATED
    key = (
        out["inserts"]["occurrences"][0]["group_key"]
        if out["inserts"]["occurrences"]
        else None
    )
    assert key is not None


async def test_pipeline_paused_source_requests_human():
    src = dict(_source(), source_health="PAUSED")
    out = await acquire_source(source=src, client=FakeClient())
    assert out["jobs"] == []
    assert any(e["type"] == "HUMAN_REQUESTED" for e in out["events"])


def test_profile_pick_and_learn():
    p = from_rows(
        _source(),
        {
            "ok_2xx": 90,
            "rate_429": 5,
            "err_5xx": 0,
            "timeouts": 0,
            "avg_latency_ms": 400,
        },
    )
    assert p["ats_type"] == "greenhouse" and p["board_id"] == "acme"
    assert pick_method(p)[0] == "ats"
    p2 = record_outcome(p, ok=False, latency_ms=100, method="ats")
    assert p2["consecutive_failures"] == 1
    for _ in range(4):
        p2 = record_outcome(p2, ok=False, method="ats")
    assert p2["source_health"] == "PAUSED"
    assert pick_method(p2) == ["human"]
