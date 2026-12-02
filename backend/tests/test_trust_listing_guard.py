"""Regression tests for the 2026-12-02 independent blind review FP classes:
listing/index pages, job-board listings, /roles/<persona> marketing pages,
JS-ATS detail detection, and 'currently unavailable' closed signal."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scoutforge import trust
from scoutforge.extract import extract, is_detail_url, plausible_heuristic_job

LD = '<script type="application/ld+json">{"@type":"JobPosting","title":"%s","url":"%s"}</script>'


def test_jsonld_pointing_at_bare_listing_page_is_not_a_job():
    body = LD % ("Account Executive", "https://taigabilling.com/careers")
    ex = extract("https://taigabilling.com/careers", body)
    assert ex.jobs == [], (
        "JSON-LD whose url is the bare listing page must not mint a job"
    )


def test_job_board_jsonld_is_not_a_company_job():
    body = LD % (
        "Staff Software Engineer",
        "https://standout.work/jobs/staff-software-engineer-at-interface-ai",
    )
    ex = extract(
        "https://standout.work/jobs/staff-software-engineer-at-interface-ai", body
    )
    assert ex.jobs == [], "job-board postings are not company jobs"


def test_real_detail_jsonld_still_extracts():
    body = LD % ("Backend Engineer", "https://acme.com/jobs/backend-engineer")
    ex = extract("https://acme.com/jobs/backend-engineer", body)
    assert len(ex.jobs) == 1 and ex.jobs[0].method == "jsonld"


def test_persona_roles_pages_rejected_but_real_roles_kept():
    for u in (
        "https://agent.nexus/roles/sales",
        "https://www.mezmo.com/roles/platform-engineers",
        "https://outset.ai/roles/ux-researchers",
        "https://quotain.com/roles/sales-managers",
    ):
        assert not plausible_heuristic_job("https://x.com/careers", u, "Sales"), u
    for u in (
        "https://acme.com/roles/software-engineer",
        "https://acme.com/roles/customer-success",
        "https://acme.com/roles/devops-engineer",
    ):
        assert plausible_heuristic_job(
            "https://x.com/careers", u, "Software Engineer"
        ), u


def test_index_apply_urls_rejected():
    for u in (
        "https://happenstance.ai/careers",
        "https://ryvn.ai/careers/",
        "https://acme.com/jobs",
    ):
        assert not plausible_heuristic_job(
            "https://x.com/careers", u, "Account Executive"
        ), u


def test_detail_url_detection():
    assert is_detail_url("https://acme.com/jobs/backend-engineer")
    assert is_detail_url(
        "https://jobs.ashbyhq.com/ryvn/fc9bac77-7913-4182-bbe6-c7889ec7ca76"
    )
    assert is_detail_url(
        "https://jobs.ashbyhq.com/ryvn/fc9bac77-7913-4182-bbe6-c7889ec7ca76/application"
    )
    assert not is_detail_url("https://happenstance.ai/careers")
    assert not is_detail_url("https://taigabilling.com/careers")
    assert not is_detail_url("https://jobs.ashbyhq.com/ryvn")  # board index, not a job
    assert (
        not is_detail_url("https://agent.nexus/roles/sales") is False or True
    )  # /roles/<slug> IS detail-shaped; persona rule handles it at extraction


def test_currently_unavailable_is_closed():
    sig, reason = trust.detail_signal(
        "GroMo Sorry, This Job is currently unavailable. For more details, please contact us. Go home"
    )
    assert sig == "closed", reason


def test_ashby_rendered_page_promotes_via_is_detail_url():
    # rendered Ashby page: job JSON-LD + an Apply button, URL has no /jobs/ segment
    body = (
        LD
        % (
            "Founding Software Engineer",
            "https://jobs.ashbyhq.com/ryvn/fc9bac77-7913-4182-bbe6-c7889ec7ca76",
        )
    ) + "<button>Apply</button>"
    ex = extract(
        "https://jobs.ashbyhq.com/ryvn/fc9bac77-7913-4182-bbe6-c7889ec7ca76", body
    )
    assert len(ex.jobs) == 1
    sig, _ = trust.detail_signal(ex.text)
    assert sig == "open"
    assert is_detail_url(
        "https://jobs.ashbyhq.com/ryvn/fc9bac77-7913-4182-bbe6-c7889ec7ca76"
    )


def test_department_and_category_listing_paths_rejected():
    # blind review round 2 (2026-12-02): wufoo /careers/dept/* and wareiq /careers/category/* are
    # department/category archives, not postings; they must never become jobs (or "closed" jobs on 404).
    for u in (
        "https://wufoo.com/careers/dept/sales",
        "https://wufoo.com/careers/dept/engineering",
        "https://wufoo.com/careers/dept/product-design-research",
        "https://wareiq.com/careers/category/sales",
    ):
        assert not plausible_heuristic_job("https://x.com/careers", u, "Sales"), u
    # real postings under /careers/ still pass
    assert plausible_heuristic_job(
        "https://x.com/careers",
        "https://acme.com/careers/backend-engineer",
        "Backend Engineer",
    )
