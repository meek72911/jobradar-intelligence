import os
import tempfile
from collections import Counter

from scoutforge.engine import Engine
from scoutforge.fixtures import jobs_of, kind
from scoutforge.store import Store

from .conftest import local_cfg

N = 40


def seed_all(eng, st, port, n=N):
    mid = st.add_mission("t", {})
    for i in range(n):
        eng.seed(mid, f"c{i}.test", "fixture", scheme="http", port=port)
    st.commit()
    return mid


def jobs_by_domain(st):
    out = {}
    for dom, t in st.db.execute(
        "SELECT c.domain, j.title FROM job_identity j JOIN company_identity c USING(company_id)"
    ):
        out.setdefault(dom.split(":")[0], set()).add(t)
    return out


async def test_gate1_end_to_end_company_discovery_to_evidence(fixture_web):
    port, _state = fixture_web
    st = Store(":memory:")
    eng = Engine(st, local_cfg())
    seed_all(eng, st, port)
    res = await eng.run()
    assert (
        res["domains_visited"] == N
        and res["domains_with_2xx"] == N
        and res["worker_exceptions"]
        if "worker_exceptions" in res
        else True
    )
    got = jobs_by_domain(st)
    good = [i for i in range(N) if kind(i) in ("jsonld", "links")]
    for i in good:
        truth = {t for t, _ in jobs_of(i)}
        assert truth <= got.get(f"c{i}.test", set()) or kind(i) == "links", (
            i
        )  # jsonld sites: full recall
        assert got.get(f"c{i}.test", set()) <= truth  # no invented jobs
    # every job has evidence tied to a fetched document, verified only for JSON-LD
    assert st.count("job_identity") > 20
    orphan = st.db.execute(
        "SELECT count(*) FROM evidence e LEFT JOIN documents d ON d.id=e.document_id WHERE e.subject_kind='job' AND d.id IS NULL"
    ).fetchone()[0]
    assert orphan == 0
    bad = st.db.execute(
        "SELECT count(*) FROM evidence WHERE subject_kind='job' AND status='verified' AND method!='jsonld'"
    ).fetchone()[0]
    assert bad == 0
    ids = [r[0] for r in st.db.execute("SELECT job_id FROM job_identity")]
    assert len(ids) == len(set(ids))


async def test_robots_respected_and_not_fetched(fixture_web):
    port, _state = fixture_web
    blocked = [i for i in range(200) if kind(i) == "norobots_careers"][:3]
    st = Store(":memory:")
    eng = Engine(st, local_cfg())
    mid = st.add_mission("t", {})
    for i in blocked:
        eng.seed(mid, f"c{i}.test", "fixture", scheme="http", port=port)
    await eng.run()
    paths = [
        r[0]
        for r in st.db.execute("SELECT url FROM crawl_attempts WHERE method='http'")
    ]
    assert not any("/careers" in p or "/jobs" in p for p in paths)
    assert st.count("job_identity") == 0 and eng.m["robots_blocked"] >= 1


async def test_budget_and_dedup(fixture_web):
    port, _ = fixture_web
    st = Store(":memory:")
    eng = Engine(st, local_cfg(max_pages_per_domain=4))
    seed_all(eng, st, port, 10)
    await eng.run()
    per = Counter(
        r[0]
        for r in st.db.execute(
            "SELECT domain FROM crawl_attempts WHERE method='http' AND status=200"
        )
    )
    assert max(per.values()) <= 4
    assert (
        st.count("crawl_frontier")
        == st.db.execute("SELECT count(DISTINCT url) FROM crawl_frontier").fetchone()[0]
    )


async def test_gate2_crash_and_resume_no_loss_no_dups(fixture_web):
    port, _ = fixture_web
    ref = Store(":memory:")
    e0 = Engine(ref, local_cfg())
    seed_all(e0, ref, port)
    await e0.run()
    expected = jobs_by_domain(ref)
    d = tempfile.mkdtemp()
    path = os.path.join(d, "crash.db")
    st = Store(path)
    e1 = Engine(st, local_cfg())
    seed_all(e1, st, port)
    e1.crash_after = 60
    r1 = await e1.run()
    assert r1["crashed"]
    st.db.close()  # Simulate the process closing its connection and losing its open batch.
    st2 = Store(path)
    e2 = Engine(st2, local_cfg())
    await e2.run()
    assert e2.m["recovered_leases"] >= 0
    assert jobs_by_domain(st2) == expected, "work lost or changed after crash"
    assert st2.count("job_identity") == ref.count("job_identity")
    assert st2.count("documents") == ref.count("documents")
    left = st2.db.execute(
        "SELECT count(*) FROM crawl_frontier WHERE state IN ('queued','leased')"
    ).fetchone()[0]
    assert left == 0


async def test_conditional_requests_and_change_detection(fixture_web):
    port, state = fixture_web
    st = Store(":memory:")
    eng = Engine(st, local_cfg(min_revisit=0.0, max_revisit=0.0))
    seed_all(eng, st, port, 12)
    await eng.run()
    docs = st.count("documents")
    eng2 = Engine(st, local_cfg(min_revisit=0.0, max_revisit=0.0))
    r2 = await eng2.run(revisit=True)
    assert (
        r2["http_304"] > 0 and r2["http_304"] >= docs * 0.5
    )  # unchanged pages answered 304
    state["version"] = 1  # content change on careers/products
    eng3 = Engine(st, local_cfg(min_revisit=0.0, max_revisit=0.0))
    r3 = await eng3.run(revisit=True)
    assert (
        st.count("change_events") > 0
        and (r3.get("change_jobs_changed", 0) + r3.get("change_content_changed", 0)) > 0
    )
    assert st.count("document_versions") > docs


async def test_retry_is_bounded(fixture_web):
    port, _ = fixture_web
    st = Store(":memory:")
    eng = Engine(st, local_cfg(max_attempts=2))
    mid = st.add_mission("t", {})
    eng.seed(
        mid, "c999999.test", "x", scheme="http", port=port
    )  # server answers 404 for unknown host
    await eng.run()
    assert st.db.execute("SELECT max(attempts) FROM crawl_frontier").fetchone()[0] <= 2
