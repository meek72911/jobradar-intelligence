"""Golden regression gate for the acquisition slice.

Runs discovery/adaptive/verify-equivalents against frozen fixtures in
research/evals/acquisition/. Strategy changes must keep these green.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.acquisition.adaptive import (
    dom_text_blocks,
    propose_selectors,
    to_config,
    validate_config,
)
from app.acquisition.discovery import score_url
from app.lib.canonical import (
    canonical_key,
    content_hash,
    detect_ats,
    extract_jobposting_ld,
    normalize_ld,
    sitemap_job_urls,
    stamp_seen,
    verification_state,
)

RESEARCH = Path(__file__).resolve().parents[2] / "research" / "evals" / "acquisition"


def _load(name):
    return json.loads((RESEARCH / name).read_text())


def test_golden_greenhouse_board():
    board = json.loads((RESEARCH / "greenhouse_board.json").read_text())
    expected = _load("greenhouse_board.expected.json")
    jobs = board["jobs"]
    assert [j["title"] for j in jobs] == expected["titles"]
    assert [j["id"] for j in jobs] == expected["ats_ids"]
    assert [j["location"]["name"] for j in jobs] == expected["locations"]
    for job in jobs:
        detected = detect_ats(job["absolute_url"])
        assert detected == expected["ats"]
        assert score_url(job["absolute_url"]) >= expected["min_job_score"]
    keys = {
        canonical_key(
            {"ats_type": "greenhouse", "ats_job_id": j["id"], "title": j["title"]}
        )
        for j in jobs
    }
    assert len(keys) == expected["count"] == 2
    assert expected["canonical_keys_distinct"] is True


def test_golden_careers_page_ld_and_blocks():
    html = (RESEARCH / "careers_page.html").read_text()
    expected = _load("careers_page.expected.json")
    postings = extract_jobposting_ld(html)
    assert len(postings) == expected["ld_count"]
    assert postings[0]["title"] == expected["ld_title"]
    assert postings[0]["employer"] == expected["ld_employer"]
    assert expected["location_contains"] in postings[0]["location"]
    blocks = dom_text_blocks(html)
    texts = [b["text"] for b in blocks]
    assert sum(expected["title_contains"] in t for t in texts) >= expected["cards"]
    for banned in expected["must_not_appear"]:
        assert not any(banned in t for t in texts)


def test_golden_careers_page_adaptive_config():
    html = (RESEARCH / "careers_page.html").read_text()
    expected = _load("careers_page.expected.json")
    blocks = dom_text_blocks(html)
    fields = ["title", "location", "description"]
    selectors = {f: propose_selectors(blocks, f)[:1] for f in fields}
    assert all(selectors[f] for f in fields)
    assert expected["title_contains"] in selectors["title"][0]["value"]
    assert expected["location_contains"] in selectors["location"][0]["value"]
    verdict = validate_config(to_config(selectors, 1), blocks, fields)
    assert verdict["ok"] is True
    assert verdict["missing"] == []
    assert expected["title_contains"] in verdict["extracted"]["title"]


def test_golden_sitemap_filters_list_pages():
    xml = (RESEARCH / "sitemap.xml").read_text()
    expected = _load("sitemap.expected.json")
    urls = sitemap_job_urls(xml, base_url="https://acme.com")
    assert urls == expected["job_urls"]
    assert len(urls) == expected["count"]
    for excluded in expected["excluded"]:
        assert excluded not in urls
    assert score_url(urls[0]) > score_url("https://acme.com/blog/launch")


def test_golden_verify_equivalents():
    assert content_hash("same text") == content_hash("same text")
    assert content_hash("a") != content_hash("b")
    row = stamp_seen({"jd_text": "hello"}, "2026-09-12T00:00:00Z")
    assert row["verification"] == "VERIFIED"
    assert row["content_hash"] == content_hash("hello")
    assert verification_state({}, {"expired": True, "employer_ok": True}) == "EXPIRED"
    assert (
        verification_state({}, {"employer_ok": True, "verified_hours_ago": 0.5})
        == "VERIFIED"
    )
    normalized = normalize_ld(
        {
            "title": "X",
            "hiringOrganization": {"name": "Acme"},
            "jobLocation": {
                "address": {"addressLocality": "SF", "addressRegion": "CA"}
            },
            "description": "<p>hi</p>",
        }
    )
    assert normalized["employer"] == "Acme"
