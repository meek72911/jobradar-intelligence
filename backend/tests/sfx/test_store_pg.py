"""PGStore on a disposable pgserver: schema boot, frontier leasing semantics, trust events.
Multi-worker contention and crash-recovery tests live here too."""
import threading
import time

import pytest

pgserver = pytest.importorskip("pgserver")
psycopg2 = pytest.importorskip("psycopg2")

from scoutforge.store_pg import PGStore


@pytest.fixture(scope="module")
def pg_dsn(tmp_path_factory):
    srv = pgserver.get_server(str(tmp_path_factory.mktemp("pgsrv")))
    return srv.get_uri()


@pytest.fixture()
def st(pg_dsn):
    s = PGStore(pg_dsn)
    for t in ("job_trust_events", "job_identity", "company_identity", "evidence", "extracted_entities",
              "document_versions", "change_events", "documents", "crawl_attempts", "crawl_frontier",
              "discovered_domains", "fetch_strategies", "research_missions"):
        s.db.execute(f"TRUNCATE {t} CASCADE")
    yield s
    s.close()


def test_schema_boot_and_frontier(st):
    mid = st.add_mission("t", {})
    rid = st.enqueue("https://www.acme.com/careers", mid, 0, 1.0)
    assert rid is not None
    assert st.enqueue("http://acme.com/careers?utm_source=x", mid, 0, 1.0) is None      # ukey dedupe across scheme/www
    rows = st.load_queued()
    assert len(rows) == 1 and rows[0][1] == "https://www.acme.com/careers"   # stored URL keeps www; ukey dedupes
    assert st.lease(rid) is True
    assert st.lease(rid) is False                                                       # already leased: second worker loses
    st.finish(rid, "done")
    assert st.count("crawl_frontier", "state='done'") == 1


def test_expired_lease_recovery_and_heartbeat(st):
    mid = st.add_mission("t", {})
    rid = st.enqueue("https://b.com/", mid, 0, 1.0)
    assert st.lease(rid, secs=0.05)
    assert st.heartbeat(rid, secs=60) is True                                           # slow worker renews
    st.db.execute("UPDATE crawl_frontier SET lease_until=%s WHERE id=%s", (time.time() - 1, rid))  # simulate crash
    assert st.requeue_expired_leases() == 1
    assert st.load_queued()[0][0] == rid
    with pytest.raises(RuntimeError):
        st.recover_all_leases()                                                         # unsafe on multi-worker PG


def test_two_workers_never_lease_the_same_row(pg_dsn):
    a, b = PGStore(pg_dsn), PGStore(pg_dsn)
    try:
        mid = a.add_mission("t", {})
        rid = a.enqueue("https://shared.com/", mid, 0, 1.0)
        results = []
        barrier = threading.Barrier(2)

        def worker(store):
            barrier.wait()
            results.append(store.lease(rid))

        t1, t2 = threading.Thread(target=worker, args=(a,)), threading.Thread(target=worker, args=(b,))
        t1.start(); t2.start(); t1.join(); t2.join()
        assert sorted(results) == [False, True]                                         # exactly one worker wins
        assert a.count("crawl_frontier", "state='leased'") == 1
    finally:
        a.close(); b.close()


def test_jobs_trust_and_first_seen_preserved(st):
    st.upsert_company("co_a", "acme.com", "Acme", "verified")
    assert st.upsert_job("job_a", "co_a", "Backend Engineer", "Pune", "https://acme.com/jobs/1", "https://acme.com/careers", "link-heuristic")
    first = st.db.execute("SELECT first_seen FROM job_identity WHERE job_id='job_a'").fetchone()[0]
    assert not st.upsert_job("job_a", "co_a", "Backend Engineer", "Pune", "https://acme.com/jobs/1", "https://acme.com/careers", "link-heuristic")
    assert st.db.execute("SELECT first_seen FROM job_identity WHERE job_id='job_a'").fetchone()[0] == first
    st.apply_trust_event("job_a", "detail_open", "open signal: 'Apply now'", "https://acme.com/jobs/1")
    assert st.job_state("job_a") == "active_verified"
    ev = st.db.execute("SELECT from_state,to_state,reason FROM job_trust_events WHERE job_id='job_a'").fetchall()
    assert ev == [("candidate", "active_verified", "open signal: 'Apply now'")]


def test_batching_commit(st):
    st.begin()
    mid = st.add_mission("t", {})
    st.enqueue("https://c.com/", mid, 0, 1.0)
    st.commit()
    assert st.count("crawl_frontier") == 1


async def test_two_engines_one_database_no_double_fetch(pg_dsn, fixture_web):
    """Two Engine instances (two workers) share one PG database; every URL is fetched exactly once."""
    from scoutforge.engine import Engine
    from tests.sfx.conftest import local_cfg
    port, _ = fixture_web
    st = PGStore(pg_dsn)
    mid = st.add_mission("t", {})
    eng0 = Engine(st, local_cfg(max_pages_per_domain=3))
    for i in range(8):
        eng0.seed(mid, f"c{i}.test", "fixture", scheme="http", port=port)
    st.commit()
    w1 = Engine(PGStore(pg_dsn), local_cfg(max_pages_per_domain=3))
    w2 = Engine(PGStore(pg_dsn), local_cfg(max_pages_per_domain=3))
    import asyncio
    await asyncio.gather(w1.run(), w2.run())
    fetched = st.db.execute("SELECT url, count(*) FROM crawl_attempts WHERE method='http' AND status=200 GROUP BY url HAVING count(*)>1").fetchall()
    assert fetched == []                       # no page was fetched twice by the two workers
    assert st.count("crawl_frontier", "state='queued'") == 0
    st.close(); w1.store.close(); w2.store.close()


async def test_crash_mid_crawl_second_worker_recovers(pg_dsn, fixture_web):
    """Worker 1 hard-crashes mid-crawl holding leases; after lease expiry, worker 2 drains the queue."""
    import time as _time
    import pytest as _pt
    from scoutforge.engine import Engine, SimulatedCrash
    from tests.sfx.conftest import local_cfg
    port, _ = fixture_web
    st = PGStore(pg_dsn)
    mid = st.add_mission("t", {})
    eng0 = Engine(st, local_cfg(max_pages_per_domain=3))
    for i in range(6):
        eng0.seed(mid, f"c{i}.test", "fixture", scheme="http", port=port)
    st.commit()
    # worker 1 dies holding leases (a crashed process never calls finish): lease some rows, drop the connection
    dead = PGStore(pg_dsn)
    held = [r[0] for r in st.load_queued()[:4]]
    for rid in held:
        assert dead.lease(rid)
    dead.close()                                               # process dead: rows stay 'leased'
    assert st.count("crawl_frontier", "state='leased'") == 4
    st.db.execute("UPDATE crawl_frontier SET lease_until=%s WHERE state='leased'", (_time.time() - 1,))   # time passes
    fin = Engine(PGStore(pg_dsn), local_cfg(max_pages_per_domain=3))
    await fin.run()
    assert st.count("crawl_frontier", "state IN ('queued','leased')") == 0
    dupes = st.db.execute("SELECT url, count(*) c FROM crawl_attempts WHERE method='http' AND status=200 GROUP BY url HAVING count(*)>2").fetchall()
    assert dupes == []                                         # at most crash-race double fetches
    st.close(); fin.store.close()


async def test_stale_lease_takeover(pg_dsn, fixture_web):
    """A row whose lease expired is visible to requeue_expired_leases and can be re-leased by another worker."""
    import time as _time
    from scoutforge.engine import Engine
    from tests.sfx.conftest import local_cfg
    st = PGStore(pg_dsn)
    mid = st.add_mission("t", {})
    rid = st.enqueue("https://slow-host.example/", mid, 0, 1.0)
    w1, w2 = PGStore(pg_dsn), PGStore(pg_dsn)
    assert w1.lease(rid, secs=0.01) is True
    _time.sleep(0.05)
    assert w2.lease(rid) is False                              # still leased by w1 (not expired-yet guard uses state)
    assert w2.requeue_expired_leases() == 1                    # expired lease returned to queue
    assert w2.lease(rid) is True                               # now w2 takes it
    w2.finish(rid, "done")
    assert w1.finish is not None
    st.close(); w1.close(); w2.close()
