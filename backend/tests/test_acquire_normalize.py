"""ACQUIRE slice tests: NORMALIZE -> VERIFY -> DEDUPE -> CHANGES."""

from __future__ import annotations

import datetime

from app.acquisition import changes as ch_mod
from app.acquisition import dedupe as dd_mod
from app.acquisition import verify as v_mod
from app.acquisition.changes import (
    absent_signal,
    diff_jobs,
    format_salary_change,
    freshness_priority,
)
from app.acquisition.dedupe import (
    group_duplicates,
    merge_group,
    plan_inserts,
)
from app.acquisition.normalize import (
    FLAT_KEYS,
    merge_occurrences,
    normalize_job,
    prov,
)

LONG_DESC = (
    "We are hiring a backend engineer for this role. You will own "
    "responsibilities across API design, qualifications include 3+ years "
    "of Python experience, salary range listed, benefits included. "
    "Please apply with your resume. " * 2
)


def _flat(**over: object) -> dict:
    base = normalize_job({}, origin={"kind": "html", "payload": {}})["job"]
    base.update(over)  # type: ignore[arg-type]
    return base


def test_prov_shape() -> None:
    p = prov("v", "greenhouse", "https://u", "normalize:greenhouse", 0.9, False)
    assert p == {
        "value": "v",
        "source": "greenhouse",
        "source_url": "https://u",
        "method": "normalize:greenhouse",
        "confidence": 0.9,
        "verified": False,
    }


def test_flat_exact_keys() -> None:
    out = normalize_job({}, origin={"kind": "greenhouse", "payload": {}})
    assert set(out["job"].keys()) == set(FLAT_KEYS)
    assert out["job"]["id"] is None
    assert out["job"]["source_occurrences"] == 1
    assert out["job"]["ats_type"] in ("unknown", "greenhouse")
    assert out["job"]["status"] == "raw"
    assert out["job"]["currency"] == "USD"
    assert out["job"]["extraction_version"] == 1
    # Provenance mirrors every flat key.
    assert set(out["provenance"].keys()) == set(FLAT_KEYS)
    for entry in out["provenance"].values():
        assert set(entry.keys()) == {
            "value",
            "source",
            "source_url",
            "method",
            "confidence",
            "verified",
        }


def test_greenhouse_mapping() -> None:
    payload = {
        "id": 11,
        "title": "AI Engineer",
        "location": {"name": "Remote"},
        "absolute_url": "https://boards.greenhouse.io/acme/jobs/11",
        "content": "<p>Backend role with responsibilities and experience. Apply now. "
        + "x" * 60
        + "</p>",
        "first_published": "2026-09-01T00:00:00Z",
    }
    out = normalize_job(
        {"company_name": "Acme"}, origin={"kind": "greenhouse", "payload": payload}
    )
    job = out["job"]
    assert job["source_job_id"] == "11"
    assert job["title"] == "AI Engineer"
    assert job["locations"] == ["Remote"]
    assert job["canonical_url"] == "https://boards.greenhouse.io/acme/jobs/11"
    assert job["application_url"] == "https://boards.greenhouse.io/acme/jobs/11"
    assert job["date_posted"] == "2026-09-01T00:00:00Z"
    assert job["company_name"] == "Acme"
    assert job["ats_type"] == "greenhouse"
    assert "<p>" not in job["description"]


def test_lever_mapping_epoch_ms() -> None:
    payload = {
        "id": "abc-1",
        "text": "Backend Eng",
        "categories": {"location": "SF"},
        "hostedUrl": "https://jobs.lever.co/acme/abc-1",
        "descriptionPlain": LONG_DESC,
        "createdAt": 1756684800000,
    }
    out = normalize_job({}, origin={"kind": "lever", "payload": payload})
    job = out["job"]
    assert job["source_job_id"] == "abc-1"
    assert job["title"] == "Backend Eng"
    assert job["locations"] == ["SF"]
    assert job["canonical_url"] == "https://jobs.lever.co/acme/abc-1"
    assert job["date_posted"] is not None
    assert "2025" in str(job["date_posted"])
    assert job["ats_type"] == "lever"


def test_ashby_mapping() -> None:
    payload = {
        "id": "ash-9",
        "title": "Frontend Eng",
        "locationName": "NYC",
        "jobUrl": "https://jobs.ashbyhq.com/acme/ash-9",
        "descriptionPlain": LONG_DESC,
        "publishedAt": "2026-08-20T12:00:00Z",
    }
    out = normalize_job({}, origin={"kind": "ashby", "payload": payload})
    job = out["job"]
    assert job["source_job_id"] == "ash-9"
    assert job["title"] == "Frontend Eng"
    assert job["locations"] == ["NYC"]
    assert job["date_posted"] == "2026-08-20T12:00:00Z"
    assert job["ats_type"] == "ashby"


def test_workday_stub_mapping() -> None:
    payload = {
        "title": "Ops Manager",
        "externalPath": "/en-US/acme/JOB_123",
        "locationsText": "Austin, TX",
    }
    out = normalize_job({}, origin={"kind": "workday", "payload": payload})
    job = out["job"]
    assert job["title"] == "Ops Manager"
    assert job["source_job_id"] == "JOB_123"
    assert job["locations"] == ["Austin, TX"]
    assert job["ats_type"] == "workday"
    # Unknowns stay None/"" and are never guessed.
    assert job["salary_min"] is None
    assert job["salary_max"] is None
    assert job["date_posted"] is None
    assert job["company_name"] == ""


def test_jsonld_mapping_and_salary() -> None:
    payload = {
        "@type": "JobPosting",
        "title": "Data Scientist",
        "hiringOrganization": {"name": "Globex"},
        "jobLocation": {
            "address": {
                "addressLocality": "Seattle",
                "addressRegion": "WA",
                "addressCountry": "US",
            }
        },
        "baseSalary": {"value": {"minValue": 100000, "maxValue": 140000}},
        "datePosted": "2026-09-05",
        "description": "<p>Role with responsibilities, qualifications, experience. Apply.</p>"
        + "x" * 60,
    }
    out = normalize_job({}, origin={"kind": "jsonld", "payload": payload})
    job = out["job"]
    assert job["title"] == "Data Scientist"
    assert job["company_name"] == "Globex"
    assert "Seattle" in job["locations"][0]
    assert job["salary_min"] == 100000
    assert job["salary_max"] == 140000
    assert job["date_posted"] == "2026-09-05"
    assert job["ats_type"] == "unknown"


def test_unknown_stays_none() -> None:
    out = normalize_job({}, origin={"kind": "greenhouse", "payload": {"id": 1}})
    job = out["job"]
    assert job["title"] == ""
    assert job["description"] == ""
    assert job["salary_min"] is None
    assert job["salary_max"] is None
    assert job["experience_min"] is None
    assert job["company_name"] == ""


def test_merge_precedence() -> None:
    a = _flat(
        title="Eng",
        company_name="Acme",
        description="short role apply",
        date_posted="2026-09-10T00:00:00Z",
        salary_min=None,
        salary_max=None,
        source="greenhouse",
        source_job_id="1",
        ats_type="greenhouse",
        canonical_url="https://a",
        application_url="https://a",
        locations=["SF"],
        source_occurrences=1,
    )
    b = _flat(
        title="Eng",
        company_name="Acme",
        description=LONG_DESC,
        date_posted="2026-09-01T00:00:00Z",
        salary_min=90000,
        salary_max=120000,
        source="lever",
        source_job_id="2",
        ats_type="lever",
        canonical_url="https://b",
        application_url="https://b",
        locations=["SF"],
        source_occurrences=1,
    )
    merged = merge_occurrences([a, b])
    assert merged["description"] == LONG_DESC
    assert merged["date_posted"] == "2026-09-01T00:00:00Z"
    assert merged["salary_min"] == 90000
    assert merged["salary_max"] == 120000
    assert merged["source_occurrences"] == 2
    assert merged["evidence"]["merge_winners"]["description"] == 1


def test_verify_valid() -> None:
    job = _flat(
        title="Backend Engineer",
        company_name="Acme",
        canonical_url="https://acme.test/jobs/1",
        description=LONG_DESC,
        locations=["Remote"],
    )
    out = v_mod.verify_job(job)
    assert out["verdict"] == "VALID"
    assert out["confidence"] == 1.0
    assert all(c["ok"] for c in out["checks"])


def test_verify_invalid_junk() -> None:
    job = _flat(
        title="404 not found", company_name="", canonical_url="nope", description="hi"
    )
    out = v_mod.verify_job(job)
    assert out["verdict"] == "INVALID"
    assert out["confidence"] < 0.7


def test_verify_invalid_not_job_related() -> None:
    job = _flat(
        title="Great Offer",
        company_name="Acme",
        canonical_url="https://acme.test/j/1",
        description="This is a fantastic thing to buy right now, cheap cheap cheap. "
        + "x" * 60,
        locations=["NYC"],
    )
    out = v_mod.verify_job(job)
    assert out["verdict"] == "INVALID"
    reasons = " ".join(c["reason"] for c in out["checks"])
    assert "not job-related" in reasons


def test_verify_uncertain_vocab() -> None:
    job = _flat(
        title="Backend Engineer",
        company_name="Acme",
        canonical_url="https://acme.test/j/1",
        description=LONG_DESC,
        locations=["Remote"],
        employment_type="wizard-level",
        remote_type="telepathic",
    )
    out = v_mod.verify_job(job)
    assert out["verdict"] == "UNCERTAIN"


def test_verify_partially_valid_bad_salary() -> None:
    job = _flat(
        title="Backend Engineer",
        company_name="Acme",
        canonical_url="https://acme.test/j/1",
        description=LONG_DESC,
        locations=["Remote"],
        salary_min=200000,
        salary_max=100000,
    )
    out = v_mod.verify_job(job)
    assert out["verdict"] == "PARTIALLY_VALID"


def test_dedupe_exact_grouping() -> None:
    j1 = _flat(
        source_job_id="X1", ats_type="greenhouse", title="Eng", company_name="Acme"
    )
    j2 = _flat(
        source_job_id="X1", ats_type="greenhouse", title="Eng", company_name="Acme"
    )
    j3 = _flat(
        source_job_id="OTHER", ats_type="greenhouse", title="Eng", company_name="Acme"
    )
    groups = group_duplicates([j1, j2, j3])
    assert len(groups) == 2
    keys = sorted(g["key"] for g in groups)
    assert "greenhouse:X1" in keys
    big = next(g for g in groups if g["key"] == "greenhouse:X1")
    assert len(big["members"]) == 2


def test_dedupe_fuzzy_grouping() -> None:
    j1 = _flat(title="Backend Engineer", company_name="Acme", locations=["SF"])
    j2 = _flat(title="backend  engineer ", company_name="ACME", locations=["SF"])
    groups = group_duplicates([j1, j2])
    assert len(groups) == 1
    assert groups[0]["key"].startswith("fuzzy:")


def test_merge_group_reuses_normalize() -> None:
    j1 = _flat(description="short role apply", source_occurrences=1)
    j2 = _flat(description=LONG_DESC, source_occurrences=1)
    merged = merge_group([j1, j2])
    assert merged["description"] == LONG_DESC
    assert merged["source_occurrences"] == 2


def test_plan_inserts_primary_and_confidence() -> None:
    short = _flat(
        source="greenhouse",
        source_job_id="1",
        ats_type="greenhouse",
        title="Eng",
        company_name="Acme",
        description="short role apply " + "x" * 60,
        canonical_url="https://a",
        application_url="https://a",
    )
    long = _flat(
        source="lever",
        source_job_id="1",
        ats_type="greenhouse",
        title="Eng",
        company_name="Acme",
        description=LONG_DESC,
        canonical_url="https://b",
        application_url="https://b",
    )
    # Same exact key so they group together.
    long["source_job_id"] = "1"
    long["ats_type"] = "greenhouse"
    groups = group_duplicates([short, long])
    assert len(groups) == 1
    planned = plan_inserts(
        groups, None, lambda name: "co-1" if name == "Acme" else None
    )
    assert len(planned["insert"]) == 1
    assert planned["insert"][0]["company_id"] == "co-1"
    assert len(planned["occurrences"]) == 2
    primaries = [o for o in planned["occurrences"] if o["is_primary"]]
    assert len(primaries) == 1
    assert primaries[0]["canonical_url"] == "https://b"
    assert primaries[0]["dup_confidence"] == 1.0

    # Fuzzy group confidence is 0.7.
    f1 = _flat(title="Unique Title Z", company_name="Solo", locations=["Mars"])
    f2 = _flat(title="Unique Title Z", company_name="Solo", locations=["Mars"])
    for j in (f1, f2):
        j["source_job_id"] = None
    groups2 = group_duplicates([f1, f2])
    planned2 = plan_inserts(groups2, None, lambda name: None)
    assert planned2["occurrences"][0]["dup_confidence"] == 0.7


def test_diff_created_and_updated() -> None:
    new = _flat(title="Eng", description=LONG_DESC)
    created = diff_jobs(None, new)
    assert created["changed"] is True
    assert any(e["type"] == "JOB_CREATED" for e in created["events"])

    old = _flat(title="Eng", description="aaa role apply " + "x" * 60)
    upd = _flat(title="Senior Eng", description="aaa role apply " + "x" * 60)
    out = diff_jobs(old, upd)
    assert out["changed"] is True
    assert "title" in out["fields"]
    assert out["events"][0]["type"] == "JOB_UPDATED"

    same = diff_jobs(old, dict(old))
    assert same["changed"] is False
    assert same["events"] == []


def test_diff_salary_change_text() -> None:
    old = _flat(salary_min=100000, salary_max=120000)
    new = _flat(salary_min=110000, salary_max=130000)
    out = diff_jobs(old, new)
    assert "salary" in out["fields"]
    text = format_salary_change(old, new)
    assert "100000" in text and "130000" in text
    assert "Salary changed" in text
    assert text in out["events"][0]["salary_change"]


def test_absent_signal() -> None:
    assert absent_signal(True, False) == {"type": "JOB_CLOSED"}
    assert absent_signal(False, True) == {"type": "JOB_REOPENED"}
    assert absent_signal(True, True) is None
    assert absent_signal(False, False) is None


def test_freshness_tiers() -> None:
    now = datetime.datetime.now(datetime.timezone.utc)
    hot_iso = now.isoformat()
    hot = freshness_priority({"date_posted": hot_iso}, hot_iso)
    assert hot["tier"] == "hot"
    assert 0.9 <= hot["score"] <= 1.0

    warm_dt = now - datetime.timedelta(days=3)
    warm = freshness_priority({"date_posted": warm_dt.isoformat()}, hot_iso)
    assert warm["tier"] == "warm"

    cold_dt = now - datetime.timedelta(days=30)
    cold = freshness_priority({"date_posted": cold_dt.isoformat()}, hot_iso)
    assert cold["tier"] == "cold"

    unknown = freshness_priority({}, hot_iso)
    assert unknown["tier"] == "cold"
    assert unknown["score"] == 0.0


def test_public_signatures_present() -> None:
    assert callable(normalize_job)
    assert callable(merge_occurrences)
    assert callable(v_mod.verify_job)
    assert callable(group_duplicates)
    assert callable(merge_group)
    assert callable(plan_inserts)
    assert callable(diff_jobs)
    assert callable(absent_signal)
    assert callable(format_salary_change)
    assert callable(freshness_priority)
    assert hasattr(ch_mod, "salary_change_text")
    assert hasattr(dd_mod, "dedupe_key")
