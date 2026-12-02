"""One contract, two backends: every test here runs identically against the SQLite store and the
PostgreSQL store (disposable pgserver). If a behavior differs by design (conditional leases on PG),
it lives in test_store_pg.py, not here."""

import pytest

from scoutforge.store import Store

pgserver = pytest.importorskip("pgserver")
pytest.importorskip("psycopg2")
from scoutforge.store_pg import PGStore


@pytest.fixture(scope="module")
def pg_dsn(tmp_path_factory):
    return pgserver.get_server(str(tmp_path_factory.mktemp("pgsrv_contract"))).get_uri()


@pytest.fixture(params=["sqlite", "pg"])
def st(request, pg_dsn):
    if request.param == "sqlite":
        yield Store(":memory:")
    else:
        s = PGStore(pg_dsn)
        for t in (
            "job_trust_events",
            "job_identity",
            "company_identity",
            "evidence",
            "extracted_entities",
            "document_versions",
            "change_events",
            "documents",
            "crawl_attempts",
            "crawl_frontier",
            "discovered_domains",
            "fetch_strategies",
            "research_missions",
        ):
            s.db.execute(f"TRUNCATE {t} CASCADE")
        yield s
        s.close()


def test_enqueue_dedupes_url_and_ukey(st):
    mid = st.add_mission("t", {})
    assert st.enqueue("https://www.acme.com/careers", mid, 0, 1.0) is not None
    assert st.enqueue("https://www.acme.com/careers", mid, 0, 1.0) is None  # same URL
    assert (
        st.enqueue("http://acme.com/careers?utm_source=x", mid, 0, 1.0) is None
    )  # same page, other scheme/www/tracking
    assert (
        st.enqueue("https://acme.com/careers/team", mid, 0, 1.0) is not None
    )  # different page
    rows = st.load_queued()
    assert len(rows) == 2
    assert all(len(r) == 4 for r in rows)  # (id, url, depth, priority)


def test_lease_finish_expire_cycle(st):
    mid = st.add_mission("t", {})
    rid = st.enqueue("https://a.com/", mid, 0, 1.0)
    rid2 = st.enqueue("https://a.com/careers", mid, 1, 0.5)
    assert st.lease(rid)
    st.finish(rid, "done")
    assert st.count("crawl_frontier", "state='done'") == 1
    assert st.expire_domain("a.com") == 1  # depth>0 queued row expired
    assert st.count("crawl_frontier", "state='expired_budget'") == 1
    assert st.attempts_of(rid) == 1 and st.attempts_of(rid2) == 0


def test_get_doc_upsert_doc_roundtrip(st):
    assert st.get_doc("https://a.com/") is None
    did = st.upsert_doc(
        "https://a.com/",
        "a.com",
        "home",
        "et1",
        "lm1",
        "ch1",
        "sh1",
        "fh1",
        100.0,
        False,
    )
    d = st.get_doc("https://a.com/")
    assert len(d) == 8, (
        f"get_doc shape must be identical on both backends, got {len(d)} columns"
    )
    assert (d[0], d[1], d[2], d[3], d[4]) == (did, "et1", "lm1", "ch1", "fh1")
    assert (
        d[5] == 100.0 and d[6] == 1 and d[7] == 0
    )  # interval_s, fetch_count, change_count
    did2 = st.upsert_doc(
        "https://a.com/",
        "a.com",
        "home",
        "et2",
        "lm1",
        "ch2",
        "sh2",
        "fh2",
        200.0,
        True,
    )
    assert did2 == did  # same document, not a new row
    d = st.get_doc("https://a.com/")
    assert (d[1], d[3], d[4], d[5], d[6], d[7]) == (
        "et2",
        "ch2",
        "fh2",
        200.0,
        2,
        1,
    )  # changed=True bumped change_count
    st.touch_doc(did, 300.0)
    assert st.get_doc("https://a.com/")[5] == 300.0
    st.add_version(did, "ch2", "fh2", "x" * 3000, b"raw-bytes")
    exc = st.db.execute(
        "SELECT text_excerpt FROM document_versions WHERE document_id=%s"
        if False
        else "SELECT text_excerpt FROM document_versions",
        (),
    )
    row = exc.fetchone()
    assert row and len(row[0]) == 2000  # excerpt truncated like-for-like


def test_company_and_job_identity(st):
    st.upsert_company("co_a", "acme.com", "Acme", "candidate")
    st.upsert_company("co_a", "acme.com", "Acme Inc", "verified")
    st.upsert_company("co_a", "acme.com", "Acme Incorporated", "candidate")
    row = st.db.execute(
        "SELECT name, status FROM company_identity WHERE company_id='co_a'"
    ).fetchone()
    assert row[1] == "verified"  # verified is sticky, never demoted
    assert st.upsert_job(
        "job_a",
        "co_a",
        "Backend Engineer",
        "Pune",
        "https://acme.com/jobs/1",
        "https://acme.com/",
        "link-heuristic",
    )
    assert not st.upsert_job(
        "job_a",
        "co_a",
        "Backend Engineer",
        "Pune",
        "https://acme.com/jobs/1",
        "https://acme.com/",
        "link-heuristic",
    )
    assert st.job_state("job_a") == "candidate"
    st.upsert_job(
        "job_a",
        "co_a",
        "Backend Engineer II",
        "Pune",
        "https://acme.com/jobs/1",
        "https://acme.com/",
        "jsonld",
    )
    r = st.db.execute(
        "SELECT title, evidence_method, trust_state FROM job_identity WHERE job_id='job_a'"
    ).fetchone()
    assert (
        r[0] == "Backend Engineer II" and r[1] == "jsonld"
    )  # jsonld upgrades the record
    assert r[2] == "candidate"  # but never the trust state
    assert st.jobs_by_apply_url("https://acme.com/jobs/1") == ["job_a"]


def test_trust_events_identical(st):
    st.upsert_company("co_a", "acme.com", "Acme", "candidate")
    st.upsert_job(
        "job_a",
        "co_a",
        "Backend Engineer",
        "Pune",
        "https://acme.com/jobs/1",
        "https://acme.com/",
        "link-heuristic",
    )
    assert not st.set_trust("job_a", "candidate", "same")
    st.apply_trust_event(
        "job_a", "detail_open", "open signal: 'Apply now'", "https://acme.com/jobs/1"
    )
    assert st.job_state("job_a") == "active_verified"
    st.db.execute("UPDATE job_identity SET last_seen='2020-01-01' WHERE job_id='job_a'")
    assert st.mark_stale("2026-01-01") == 1
    assert st.job_state("job_a") == "stale"
    ev = st.db.execute(
        "SELECT from_state,to_state FROM job_trust_events WHERE job_id='job_a' ORDER BY id"
    ).fetchall()
    assert [tuple(e) for e in ev] == [
        ("candidate", "active_verified"),
        ("active_verified", "stale"),
    ]


def test_evidence_and_strategies(st):
    st.add_evidence(
        "company",
        "co_a",
        "official_site_name",
        "Acme",
        "https://a.com/",
        1,
        "jsonld",
        "verified",
    )
    st.add_evidence(
        "company",
        "co_a",
        "official_site_name",
        "Acme",
        "https://a.com/",
        1,
        "jsonld",
        "verified",
    )  # dup ignored
    assert st.count("evidence") == 1
    assert st.get_strategy("a.com", "home") is None
    st.record_strategy("a.com", "home", "http", True)
    assert st.get_strategy("a.com", "home") == "http"
    st.record_strategy("a.com", "home", "browser", False)
    # current semantics on BOTH backends (verified identical): last write wins on method, counters accumulate
    assert st.get_strategy("a.com", "home") == "browser"


def test_batching(st):
    st.begin()
    mid = st.add_mission("t", {})
    st.enqueue("https://c.com/", mid, 0, 1.0)
    st.commit()
    assert st.count("crawl_frontier") == 1
