"""Job trust states: JSON-LD alone is never proof; detail-page signals decide; every change is explained."""

from scoutforge import fixtures, trust
from scoutforge.engine import Engine
from scoutforge.identity import company_id, job_id
from scoutforge.store import Store

from .conftest import local_cfg


def first_of_kind(k, lo=0, hi=400):
    for n in range(lo, hi):
        if fixtures.kind(n) == k:
            return n
    raise AssertionError(f"no fixture domain of kind {k}")


# --- state machine (unit) -------------------------------------------------


def test_jsonld_alone_never_active():
    assert trust.initial_state("jsonld") == trust.STRUCTURED
    new, _why = trust.transition(trust.STRUCTURED, "structured_seen", "seen again")
    assert new == trust.STRUCTURED  # structured data can never self-upgrade to active
    assert (
        trust.transition(trust.CANDIDATE, "structured_seen", "x")[0] == trust.STRUCTURED
    )


def test_detail_signals_drive_active_and_closed():
    assert (
        trust.transition(trust.CANDIDATE, "detail_open", "apply button")[0]
        == trust.ACTIVE
    )
    assert (
        trust.transition(trust.STRUCTURED, "detail_open", "apply button")[0]
        == trust.ACTIVE
    )
    assert trust.transition(trust.ACTIVE, "detail_closed", "banner")[0] == trust.CLOSED
    assert trust.transition(trust.STRUCTURED, "gone", "404")[0] == trust.CLOSED
    assert trust.transition(trust.CLOSED, "detail_open", "live again")[1].endswith(
        "(reopened: detail page live again)"
    )


def test_stale_only_from_unconfirmed_states():
    assert trust.transition(trust.STRUCTURED, "stale", "old")[0] == trust.STALE
    assert trust.transition(trust.CLOSED, "stale", "old")[0] == trust.CLOSED
    assert trust.transition(trust.REJECTED, "detail_closed", "x")[0] == trust.REJECTED


def test_detail_signal_closed_beats_open():
    sig, reason = trust.detail_signal(
        "Great role. Apply now! ... This position is no longer available."
    )
    assert sig == "closed" and "closed signal" in reason
    assert trust.detail_signal("Click Apply now to send your CV")[0] == "open"
    assert trust.detail_signal("We are a company that builds platforms")[0] is None
    assert trust.detail_signal("Sorry, the page was not found")[0] == "closed"


# --- store -----------------------------------------------------------------


def test_store_trust_events_and_mark_stale():
    st = Store(":memory:")
    st.upsert_job(
        "job_a",
        "co_a",
        "Backend Engineer",
        "Pune",
        "http://x.test/jobs/1",
        "http://x.test/careers",
        "link-heuristic",
    )
    assert st.job_state("job_a") == "candidate"
    assert not st.set_trust("job_a", "candidate", "same")  # no-op, no event
    st.apply_trust_event(
        "job_a", "detail_open", "open signal: 'Apply now'", "http://x.test/jobs/1"
    )
    assert st.job_state("job_a") == "active_verified"
    st.db.execute("UPDATE job_identity SET last_seen='2020-01-01' WHERE job_id='job_a'")
    assert st.mark_stale("2026-01-01") == 1
    assert st.job_state("job_a") == "stale"
    ev = [
        tuple(r)
        for r in st.db.execute(
            "SELECT from_state,to_state,reason,source_url FROM job_trust_events WHERE job_id='job_a' ORDER BY id"
        )
    ]
    assert [e[1] for e in ev] == [
        "active_verified",
        "stale",
    ]  # every transition explained
    assert all(e[2] for e in ev)


# --- engine end-to-end on the synthetic fixture web -------------------------


async def test_engine_trust_states_open_and_closed(fixture_web):
    port, _ = fixture_web
    n_jsonld = first_of_kind("jsonld")
    n_links = first_of_kind("links")
    n_closed = first_of_kind(
        "jsonld", n_jsonld + 1
    )  # JSON-LD present AND page says closed: closed must win
    fixtures.CLOSED_DOMAINS.add(n_closed)
    fixtures.render.cache_clear()
    try:
        st = Store(":memory:")
        eng = Engine(st, local_cfg(max_pages_per_domain=60))
        mid = st.add_mission("t", {})
        for n in (n_jsonld, n_links, n_closed):
            eng.seed(mid, f"c{n}.test", "fixture", scheme="http", port=port)
        st.commit()
        await eng.run()
        states = {}
        for jid, dom, state in st.db.execute(
            "SELECT j.job_id, c.domain, j.trust_state FROM job_identity j JOIN company_identity c ON c.company_id=j.company_id"
        ):
            states.setdefault(dom, set()).add(state)
        assert states[f"c{n_jsonld}.test"] == {
            "active_verified"
        }  # JSON-LD + live detail page
        assert states[f"c{n_links}.test"] == {
            "active_verified"
        }  # heuristic link + live detail page
        assert states[f"c{n_closed}.test"] == {
            "closed"
        }  # JSON-LD/heuristic present but page says closed
        n_events = st.count("job_trust_events")
        assert n_events >= 3  # upgrades + close are all explained
    finally:
        fixtures.CLOSED_DOMAINS.discard(n_closed)
        fixtures.render.cache_clear()


async def test_engine_budget_too_small_for_detail_pages_leaves_candidates(fixture_web):
    port, _ = fixture_web
    n_links = first_of_kind("links")
    st = Store(":memory:")
    eng = Engine(
        st, local_cfg(max_pages_per_domain=2)
    )  # home + careers only: no job detail page fetched
    mid = st.add_mission("t", {})
    eng.seed(mid, f"c{n_links}.test", "fixture", scheme="http", port=port)
    st.commit()
    await eng.run()
    states = {r[0] for r in st.db.execute("SELECT trust_state FROM job_identity")}
    assert states == {"candidate"}  # never promoted without the detail page


async def test_engine_apply_url_404_closes_job(fixture_web):
    port, _ = fixture_web
    n_links = first_of_kind("links")
    st = Store(":memory:")
    eng = Engine(st, local_cfg(max_pages_per_domain=5))
    mid = st.add_mission("t", {})
    eng.seed(mid, f"c{n_links}.test", "fixture", scheme="http", port=port)
    cid = company_id(f"c{n_links}.test:80")
    gone_url = f"http://c{n_links}.test:{port}/jobs/no-such-role"
    jid = job_id(cid, "Backend Engineer", "Pune, IN", gone_url)
    st.upsert_job(
        jid,
        cid,
        "Backend Engineer",
        "Pune, IN",
        gone_url,
        f"http://c{n_links}.test/careers",
        "link-heuristic",
    )
    st.enqueue(gone_url, mid, 1, 1.0)
    st.commit()
    await eng.run()
    assert st.job_state(jid) == "closed"
    ev = st.db.execute(
        "SELECT reason FROM job_trust_events WHERE job_id=? AND to_state='closed'",
        (jid,),
    ).fetchone()
    assert ev and "404" in ev[0]
