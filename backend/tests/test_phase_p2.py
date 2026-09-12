"""P2 tests: detection, sitemap, JSON-LD, canonical, verification, versioning."""

from app.lib.canonical import (
    canonical_key,
    content_hash,
    detect_ats,
    extract_jobposting_ld,
    sitemap_job_urls,
    verification_state,
    version_changed,
)


def test_detect_known_ats():
    assert detect_ats("https://boards.greenhouse.io/acme")["ats_type"] == "greenhouse"
    assert detect_ats("https://boards.greenhouse.io/acme")["board_hint"] == "acme"
    assert detect_ats("https://jobs.lever.co/acme")["ats_type"] == "lever"
    assert detect_ats("https://jobs.ashbyhq.com/acme")["ats_type"] == "ashby"
    assert (
        detect_ats("https://acme.wd5.myworkdayjobs.com/External")["ats_type"]
        == "workday"
    )


def test_detect_unknown_stays_unknown():
    assert detect_ats("https://acme.com/careers") == {
        "ats_type": "unknown",
        "board_hint": None,
    }
    assert detect_ats("")["ats_type"] == "unknown"


def test_sitemap_keeps_leaf_pages():
    xml = """<urlset><url><loc>https://a.co/jobs/eng-123</loc></url>
    <url><loc>https://a.co/jobs?search=x</loc></url>
    <url><loc>https://a.co/about</loc></url>
    <url><loc>https://a.co/jobs/eng-123</loc></url></urlset>"""
    assert sitemap_job_urls(xml) == ["https://a.co/jobs/eng-123"]


LD = """<html><head><script type="application/ld+json">
{"@context":"https://schema.org/","@type":"JobPosting","title":"AI Eng",
 "datePosted":"2026-09-01",
 "hiringOrganization":{"@type":"Organization","name":"Acme"},
 "jobLocation":{"@type":"Place","address":{"addressLocality":"Remote","addressCountry":"US"}},
 "jobLocationType":"TELECOMMUTE",
 "baseSalary":{"@type":"MonetaryAmount","currency":"USD","value":{"minValue":120000,"maxValue":160000}},
 "description":"<p>Build things</p>"}
</script></head></html>"""


def test_jsonld_extraction():
    out = extract_jobposting_ld(LD)
    assert len(out) == 1
    j = out[0]
    assert j["title"] == "AI Eng" and j["employer"] == "Acme" and j["remote"] is True
    assert j["salary_min"] == 120000 and j["posted_at"] == "2026-09-01"
    assert "Build things" in j["description"] and "<p>" not in j["description"]


def test_jsonld_ignores_broken_and_non_jobs():
    html = '<script type="application/ld+json">{oops</script><script type="application/ld+json">{"@type":"Article"}</script>'
    assert extract_jobposting_ld(html) == []
    assert extract_jobposting_ld("") == []


def test_canonical_prefers_ids_then_fuzzy():
    assert canonical_key({"ats_type": "gh", "ats_job_id": "11"}) == "gh:11"
    a = canonical_key({"employer": "Acme", "title": "AI Eng", "location": "Remote"})
    b = canonical_key({"company": "acme ", "title": "ai  eng", "location": "remote"})
    assert a == b and a.startswith("fuzzy:")


def test_verification_states():
    assert verification_state({}, {"expired": True}) == "EXPIRED"
    assert verification_state({}, {"employer_ok": False}) == "UNCERTAIN"
    assert (
        verification_state({}, {"employer_ok": True, "verified_hours_ago": 0.1})
        == "VERIFIED"
    )
    assert (
        verification_state({}, {"employer_ok": True, "verified_hours_ago": 5})
        == "RECENTLY_VERIFIED"
    )
    assert (
        verification_state({}, {"employer_ok": True, "verified_hours_ago": 50})
        == "STALE"
    )


def test_versioning_detects_edits():
    changed, h1 = version_changed(None, "salary 100k")
    assert changed is True
    changed, h2 = version_changed(h1, "salary 100k")
    assert changed is False and h1 == h2
    changed, h3 = version_changed(h1, "salary 120k")
    assert changed is True and h3 != h1


def test_hash_stable():
    assert content_hash("x") == content_hash("x") and len(content_hash("x")) == 32
