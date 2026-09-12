"""Lane B tests: fabrication gate, calibration, interview metric, pre-tailor."""

from fastapi.testclient import TestClient

import app.routes.metrics as metrics_mod
import app.workers.tailoring as tailor_mod
from app.lib.competition import DEFAULT_WEIGHTS, backtest_weights, calibrated_score
from app.lib.fabcheck import bullet_supported, check_tailored
from app.main import app

SRC = "Senior AI Engineer at Acme 2021-2026. Built realtime inference pipeline serving 10k rps. Led team of 4. Python, Kubernetes."


def test_supported_bullet_passes():
    assert bullet_supported(
        "Built realtime inference pipeline serving 10k rps at Acme",
        __import__("app.lib.fabcheck", fromlist=["tokens"]).tokens(SRC),
    )


def test_fabricated_bullet_blocked():
    out = check_tailored(
        {
            "bullets": [
                "Won Nobel Prize for quantum teleportation",
                "Built realtime inference pipeline",
            ]
        },
        SRC,
    )
    assert out["ok"] is False and len(out["unsupported"]) == 1


def test_empty_resume_blocks_everything():
    assert check_tailored({"bullets": ["Did things"]}, "")["ok"] is False


def test_summary_checked_too():
    out = check_tailored(
        {
            "bullets": ["Built realtime inference pipeline"],
            "summary": "Astronaut and brain surgeon",
        },
        SRC,
    )
    assert out["ok"] is False and any("summary" in u for u in out["unsupported"])


def test_calibrated_defaults_match_heuristic():
    from app.workers.matching import competition_score

    assert calibrated_score(45, 1) == competition_score(45, 1)


def test_backtest_prefers_separating_weights():
    cases = [
        {"team_size": 30, "age_days": 1, "interviewed": True},
        {"team_size": 40, "age_days": 2, "interviewed": True},
        {"team_size": 9000, "age_days": 30, "interviewed": False},
        {"team_size": 8000, "age_days": 25, "interviewed": False},
    ]
    w = backtest_weights(cases)
    assert abs(w["age"] + w["size"] - 1.0) < 1e-9


def test_backtest_empty_returns_defaults():
    assert backtest_weights([]) == DEFAULT_WEIGHTS


class Q:
    def __init__(self, data=None):
        self._data = data or []

    def select(self, *a):
        return self

    def eq(self, *a):
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a):
        return self

    def execute(self):
        return self

    @property
    def data(self):
        return self._data

    def update(self, row):
        self._updated = row
        return self


class FakeSB:
    def __init__(self):
        self.matches = Q(
            [
                {
                    "id": "m1",
                    "status": "pending",
                    "postings": {"jd_text": "Build pipelines"},
                }
            ]
        )
        self.resumes = Q([{"source_text": SRC}])
        self.receipts = Q([{"id": "r1"}, {"id": "r2"}])
        self.updates = Q(
            [{"parsed_status": "Interviewing"}, {"parsed_status": "Applied"}]
        )

    def table(self, name):
        return {
            "matches": self.matches,
            "resumes": self.resumes,
            "receipts": self.receipts,
            "status_updates": self.updates,
        }[name]


def test_metric_math():
    metrics_mod.supabase = lambda: FakeSB()
    c = TestClient(app, raise_server_exceptions=False)
    r = c.get("/metrics/interviews/u", headers={"Authorization": "Bearer dev:u"})
    assert r.json() == {
        "applied": 2,
        "interviews": 1,
        "offers": 0,
        "invites_per_100": 50.0,
    }


def test_metric_rejects_cross_user():
    c = TestClient(app, raise_server_exceptions=False)
    assert (
        c.get(
            "/metrics/interviews/u", headers={"Authorization": "Bearer dev:intruder"}
        ).status_code
        == 403
    )


async def test_pretailor_blocks_fabrication(monkeypatch):
    sb = FakeSB()
    monkeypatch.setattr(tailor_mod, "supabase", lambda: sb)

    async def fake_tailor(source, jd):
        return {"bullets": ["Invented quantum teleporter"]}

    monkeypatch.setattr(tailor_mod, "tailor", fake_tailor)
    out = await tailor_mod.pretailor_pending("u")
    assert out == {"tailored": 0, "blocked": 1}


def test_get_match_enforces_ownership():
    import app.routes.applications as apps_mod

    class Q1:
        def __init__(self, data):
            self._data = data

        def select(self, *a):
            return self

        def eq(self, *a):
            return self

        def single(self):
            return self

        def execute(self):
            return self

        @property
        def data(self):
            return self._data

    class SB:
        def table(self, name):
            return Q1({"id": "m1", "user_id": "u"})

    apps_mod.supabase = lambda: SB()
    c = TestClient(app, raise_server_exceptions=False)
    assert (
        c.get("/matches/m1", headers={"Authorization": "Bearer dev:u"}).status_code
        == 200
    )
    assert (
        c.get(
            "/matches/m1", headers={"Authorization": "Bearer dev:intruder"}
        ).status_code
        == 403
    )
    assert c.get("/matches/m1").status_code == 401


def test_patch_match_status_save_cycle():
    import app.routes.applications as apps_mod

    class Q1:
        def __init__(self, db):
            self.db = db
            self.rows = db["matches"]

        def select(self, *a):
            return self

        def eq(self, col, val):
            self.rows = [r for r in self.rows if r.get(col) == val]
            return self

        def single(self):
            return self

        def execute(self):
            return self

        @property
        def data(self):
            return self.rows[0] if self.rows else None

        def update(self, patch):
            for r in self.rows:
                r.update(patch)
            return self

    db = {"matches": [{"id": "m1", "user_id": "u", "status": "pending"}]}
    apps_mod.supabase = lambda: type("SB", (), {"table": lambda self, n: Q1(db)})()
    c = TestClient(app, raise_server_exceptions=False)
    h = {"Authorization": "Bearer dev:u"}
    assert c.patch("/matches/m1", json={"status": "saved"}, headers=h).json() == {
        "ok": True,
        "status": "saved",
    }
    assert (
        c.patch("/matches/m1", json={"status": "applied"}, headers=h).status_code == 400
    )
    assert (
        c.patch(
            "/matches/m1",
            json={"status": "saved"},
            headers={"Authorization": "Bearer dev:intruder"},
        ).status_code
        == 403
    )


def test_funnel_math():
    import app.routes.metrics as metrics_mod

    class Q2:
        def __init__(self, rows):
            self._rows = rows

        def select(self, *a):
            return self

        def eq(self, *a):
            return self

        def limit(self, *a):
            return self

        def execute(self):
            return self

        @property
        def data(self):
            return self._rows

    class SB:
        def table(self, name):
            return {
                "matches": Q2(
                    [
                        {"status": "pending", "tailored_diff_json": {"diff": {}}},
                        {"status": "approved", "tailored_diff_json": None},
                        {"status": "applied", "tailored_diff_json": {"diff": {}}},
                    ]
                ),
                "receipts": Q2([{"id": "r1"}, {"id": "r2"}]),
                "status_updates": Q2(
                    [{"parsed_status": "Interviewing"}, {"parsed_status": "Offer"}]
                ),
            }[name]

    metrics_mod.supabase = lambda: SB()
    c = TestClient(app, raise_server_exceptions=False)
    f = c.get("/metrics/funnel/u", headers={"Authorization": "Bearer dev:u"}).json()
    assert f == {
        "matches": 3,
        "tailored": 2,
        "approved": 1,
        "submitted": 2,
        "interviews": 1,
        "offers": 1,
        "invites_per_100": 50.0,
        "submission_success": 200.0,
    }
