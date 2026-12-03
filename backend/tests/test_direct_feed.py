"""Direct-careers provenance tests (synthetic employer and records only)."""

from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routes import applications, intel
from app.workers import matching
from tests.support import MiniDB


def direct_source(job_id="role", *, company_name="Acme"):
    host = f"careers.{company_name.lower()}.example"
    url = f"https://{host}/jobs/{job_id}"
    return {
        "url": url,
        "ats_job_id": "direct:" + sha256(url.encode()).hexdigest(),
        "companies": {
            "name": company_name,
            "source": "direct-careers",
            "ats_type": "unknown",
            "careers_url": f"https://{host}/jobs",
        },
    }


@pytest.mark.parametrize(
    "url",
    [
        "https://careers.acme.example.evil.example/jobs/role",
        "https://evil.example/?redirect=https://careers.acme.example/jobs/role",
        "https://careers.acme.example@evil.example/jobs/role",
        "https://other.careers.acme.example/jobs/role",
        "http://careers.acme.example/jobs/role",
        "https://careers.acme.example:444/jobs/role",
        "https://[careers.acme.example/jobs/role",
    ],
)
def test_direct_provenance_rejects_untrusted_url(url):
    assert not matching.direct_careers_posting(direct_source() | {"url": url})


def test_direct_provenance_rejects_mislabeled_ats_and_missing_proof():
    for host in (
        "job-boards.greenhouse.io",
        "jobs.lever.co",
        "jobs.ashbyhq.com",
        "employer.wd1.myworkdayjobs.com",
    ):
        data = direct_source()
        data["companies"]["careers_url"] = f"https://{host}/company"
        data["url"] = f"https://{host}/company/jobs/role"
        assert not matching.direct_careers_posting(data)
    data = direct_source()
    assert matching.direct_careers_posting(data)
    assert not matching.direct_careers_posting(data | {"ats_job_id": "direct:fake"})
    assert not matching.direct_careers_posting(data | {"companies": None})


async def test_direct_only_in_matching_feed_and_brief_but_legacy_tracker_preserved(
    monkeypatch,
):
    direct = direct_source() | {
        "id": "new",
        "title": "AI Engineer",
        "location": "Pune",
        "verification": "VERIFIED",
    }
    legacy = direct | {
        "id": "old",
        "url": "https://job-boards.greenhouse.io/acme/jobs/42",
        "ats_job_id": "42",
        "companies": {"name": "Acme", "ats_type": "greenhouse"},
    }
    stale_matches = [
        {
            "id": posting["id"] + "-match",
            "posting_id": posting["id"],
            "user_id": "u",
            "score": score,
            "reasons_json": {"competition": 0.1},
            "postings": posting,
        }
        for posting, score in [(legacy, 0.99), (direct, 0.95)]
    ]
    db = MiniDB(
        seed={
            "profiles": [
                {
                    "user_id": "u",
                    "target_roles": ["AI Engineer"],
                    "location": "Pune",
                    "locations": ["Pune"],
                    "seniority": "entry",
                }
            ],
            "postings": [legacy, direct],
            "matches": stale_matches,
            "receipts": [
                {
                    "id": "legacy-receipt",
                    "user_id": "u",
                    "submitted_at": "2026-12-01T00:00:00Z",
                    "applications": {"postings": legacy},
                }
            ],
        }
    )
    for module in (applications, intel, matching):
        monkeypatch.setattr(module, "supabase", lambda: db)

    with TestClient(app) as client:
        auth = {"Authorization": "Bearer dev:u"}
        response = client.get("/feed/u?limit=1", headers=auth)
        assert response.status_code == 200
        assert [row["posting_id"] for row in response.json()] == ["new"]
        brief = client.get("/brief/u", headers=auth)
        assert brief.status_code == 200 and brief.json()["matched"] == 1
        tracker = client.get("/tracker/u", headers=auth)
        assert tracker.status_code == 200
        assert [r["id"] for r in tracker.json()] == ["legacy-receipt"]

    db.tables["matches"] = []
    assert await matching.run_matching("u") == {"matched": 1}
    assert [row["posting_id"] for row in db.tables["matches"]] == ["new"]
    assert len(db.tables["postings"]) == 2 and len(db.tables["receipts"]) == 1
