import os
import tempfile

from fastapi.testclient import TestClient

from scoutforge.store import Store


def test_scoutforge_routes_read_results(monkeypatch):
    p = os.path.join(tempfile.mkdtemp(), "sf.db")
    st = Store(p)
    st.upsert_company("co_1", "acme.in", "Acme", "verified")
    st.upsert_job(
        "job_1",
        "co_1",
        "Backend Engineer",
        "Pune",
        "https://acme.in/jobs/1",
        "https://acme.in/careers",
        "jsonld",
    )
    st.add_evidence(
        "job",
        "job_1",
        "open_role",
        "Backend Engineer",
        "https://acme.in/careers",
        1,
        "jsonld",
        "verified",
    )
    monkeypatch.setenv("SCOUTFORGE_DB", p)
    from app.main import app

    c = TestClient(app, headers={"Authorization": "Bearer dev:u"})
    assert TestClient(app).get("/scoutforge/stats").status_code == 401  # auth required
    j = c.get("/scoutforge/jobs", params={"domain": "acme.in"})
    assert j.status_code == 200 and j.json()["jobs"][0]["confidence"] == "verified"
    assert (
        c.get("/scoutforge/jobs", params={"domain": "bad domain!"}).status_code == 422
    )
    assert c.get("/scoutforge/stats").json()["jobs"] == 1
    assert (
        c.get("/scoutforge/evidence", params={"subject_id": "job_1"}).json()[
            "evidence"
        ][0]["source_url"]
        == "https://acme.in/careers"
    )
