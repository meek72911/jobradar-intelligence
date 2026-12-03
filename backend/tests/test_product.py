"""Logged-in product routes: profile, resumes, answers, settings, companies,
applications, inbox, council, evidence."""

from fastapi.testclient import TestClient

import app.routes.product as product_mod
from app.main import app
from tests.support import MiniDB

AUTH = {"Authorization": "Bearer dev:u"}
SRC = "Senior AI Engineer at Acme 2021-2026.\nExperience:\n- Built realtime inference pipeline serving 10k rps\n- Led team of 4 engineers\nProjects:\n- Realtime bidding engine in Python\nSkills: Python, Kubernetes, AWS.\nEducation: BSc Computer Science.\nCertifications: AWS SA."


def _db():
    return MiniDB(
        seed={
            "profiles": [{"user_id": "u"}],
            "companies": [{"id": "c1", "name": "Acme"}],
            "postings": [{"id": "p1", "company_id": "c1"}],
            "matches": [
                {
                    "id": "m1",
                    "user_id": "u",
                    "posting_id": "p1",
                    "score": 0.9,
                    "status": "pending",
                    "postings": {
                        "jd_text": "Build pipelines",
                        "url": "https://x",
                        "companies": {"name": "Acme", "team_size": 40},
                    },
                }
            ],
            "resumes": [
                {
                    "user_id": "u",
                    "variant_key": "base",
                    "source_text": SRC,
                    "version": 3,
                }
            ],
            "applications": [
                {"id": "a1", "user_id": "u", "approval_state": "approved"}
            ],
            "status_updates": [
                {"id": "s1", "user_id": "u", "parsed_status": "Interviewing"}
            ],
        }
    )


def _c(db):
    product_mod.supabase = lambda: db
    return TestClient(app, raise_server_exceptions=False)


def test_profile_saves_allowed_fields_only():
    c = _c(_db())
    rows = c.post(
        "/profile/u", json={"target_roles": ["AI"], "hacker": True}, headers=AUTH
    ).json()
    assert rows[0]["target_roles"] == ["AI"] and "hacker" not in rows[0]
    assert (
        c.post(
            "/profile/u", json={}, headers={"Authorization": "Bearer dev:x"}
        ).status_code
        == 403
    )


def test_resume_upload_versions_and_health():
    c = _c(_db())
    r = c.post(
        "/resumes/u/upload",
        json={"source_text": SRC, "variant_key": "base"},
        headers=AUTH,
    ).json()
    assert r["version"] == 4 and r["health"]["score"] > 50
    assert r["health"]["parts"]["structure"] == 100
    assert (
        c.post(
            "/resumes/u/upload", json={"source_text": "tiny"}, headers=AUTH
        ).status_code
        == 400
    )
    assert len(c.get("/resumes/u", headers=AUTH).json()) == 2


def test_answers_crud():
    c = _c(_db())
    assert c.get("/answers/u", headers=AUTH).json() == []
    c.put(
        "/answers/u/work_auth", json={"answer": "Yes", "approved": True}, headers=AUTH
    )
    rows = c.get("/answers/u", headers=AUTH).json()
    assert rows[0]["approved"] is True
    assert c.put("/answers/u/x", json={"answer": " "}, headers=AUTH).status_code == 400


def test_settings_defaults_and_lock():
    c = _c(_db())
    d = c.get("/settings/u", headers=AUTH).json()
    assert d["discovery_on"] is True
    # no approval toggle exists by design — unknown keys ignored, nothing disables the gate
    c.put(
        "/settings/u",
        json={"approval_required": False, "email_monitoring_on": True},
        headers=AUTH,
    )
    saved = c.get("/settings/u", headers=AUTH).json()
    assert saved["email_monitoring_on"] is True and "approval_required" not in saved


def test_companies_with_counts_and_watch_flag():
    db = _db()
    db.tables["company_watchlists"] = [{"user_id": "u", "company_id": "c1"}]
    db.tables["postings"].extend(
        [
            {
                "company_id": "c1",
                "verification": "VERIFIED",
                "url": "https://careers.example.com/jobs/a",
                "ats_job_id": "direct:" + "a" * 64,
                "companies": {
                    "ats_type": "unknown",
                    "source": "direct-careers",
                    "careers_url": "https://careers.example.com/",
                },
            },
            {
                "company_id": "c1",
                "verification": "VERIFIED",
                "url": "https://jobs.lever.co/example/legacy",
                "ats_job_id": "legacy",
                "companies": {"ats_type": "lever"},
            },
        ]
    )
    c = _c(db)
    rows = c.get("/companies", headers=AUTH).json()
    assert rows[0]["open_roles"] == 1 and rows[0]["watched"] is True
    assert c.get("/companies").status_code == 401


def test_applications_list_and_filter():
    c = _c(_db())
    assert len(c.get("/applications/u", headers=AUTH).json()) == 1
    assert c.get("/applications/u?status=approved", headers=AUTH).json() != []
    assert c.get("/applications/u?status=rejected", headers=AUTH).json() == []


def test_inbox_list_filter_and_clear():
    c = _c(_db())
    assert len(c.get("/inbox/u", headers=AUTH).json()) == 1
    assert len(c.get("/inbox/u?category=interview", headers=AUTH).json()) == 1
    assert c.get("/inbox/u?category=rejected", headers=AUTH).json() == []
    assert c.delete("/inbox/u/messages", headers=AUTH).json() == {"ok": True}
    assert c.get("/inbox/u", headers=AUTH).json() == []


def test_council_run_persists_session():
    c = _c(_db())
    r = c.post("/council/m1", headers=AUTH).json()
    assert r["verdict"]["recommendation"] in ("APPLY", "REVIEW", "WATCH", "SKIP")
    assert r["verdict"]["confidence"] > 0 and r["verdict"]["first_step"]
    assert "session_id" in r
    assert c.post("/council/nope", headers=AUTH).status_code == 404


def test_evidence_map_traces_bullets():
    db = _db()
    db.tables["matches"][0]["tailored_diff_json"] = {
        "diff": {"bullets": ["Built realtime inference pipeline serving 10k rps"]}
    }
    c = _c(db)
    out = c.get("/evidence/m1", headers=AUTH).json()
    assert out[0]["verified"] is True and out[0]["evidence"][0]["line"] >= 1


def test_profile_get_null_for_new_user():
    import app.routes.product as product_mod

    class Q:
        def __init__(self, rows):
            self._rows = rows

        def select(self, *a):
            return self

        def eq(self, *a):
            return self

        def execute(self):
            return self

        @property
        def data(self):
            return self._rows

    class SB:
        def table(self, name):
            return Q([])

    product_mod.supabase = lambda: SB()
    c = TestClient(app, raise_server_exceptions=False)
    assert c.get("/profile/u", headers=AUTH).json() is None


def test_parse_includes_verification():
    import app.routes.inbox as inbox_mod

    class QR:
        def execute(self):
            return self

        @property
        def data(self):
            return [{"id": "s1"}]

    class Q:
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
            return {"user_id": "u"}

        def insert(self, row):
            return QR()

    class SB:
        def table(self, name):
            return Q()

    inbox_mod.supabase = lambda: SB()
    c = TestClient(app, raise_server_exceptions=False)
    r = c.post(
        "/inbox/parse",
        json={
            "subject": "Verify your application",
            "snippet": "Your code is 482913",
            "application_id": "a1",
        },
        headers=AUTH,
    ).json()
    assert r["suggestion"]["status"] == "Verification"
    assert r["verification"]["required"] is True
    assert "482913" in r["verification"]["codes"]
