from collections import Counter

from scoutforge.engine import Engine
from scoutforge.frontier import Frontier
from scoutforge.store import Store

from .conftest import local_cfg


def test_aging_prevents_starvation():
    f = Frontier("priority", 0.0, 1)
    f.push("https://h.com/p/low", 3, row_id=1)  # low value, queued first
    f.push("https://h.com/careers-0", 1, prio=1.0)
    popped = []
    for i in range(1, 60):  # a steady stream of better newcomers
        it = f.pop_ready(1e12)
        popped.append(it.url)
        f.done("h.com")
        if it.url.endswith("/p/low"):
            break
        f.push(f"https://h.com/careers-{i}", 1, prio=1.0)
    assert (
        popped[-1] == "https://h.com/p/low" and len(popped) <= 30
    )  # aging bonus lets the old item through (~21 pops)


def test_drop_hosts_and_size_accounting():
    f = Frontier("priority", 0.0, 1)
    for i in range(5):
        f.push(f"https://a.com/x{i}", 1)
    f.push("https://b.com/y", 1)
    assert (
        f.drop_hosts(["a.com"]) == 5
        and len(f) == 1
        and f.pop_ready(1e9).host == "b.com"
    )


def test_url_dedupe_across_scheme_and_www(tmp_path):
    st = Store(":memory:")
    a = st.enqueue("https://www.acme.com/careers", 1, 1, 1.0)
    assert a is not None
    assert (
        st.enqueue("http://acme.com/careers?utm_source=x", 1, 1, 1.0) is None
    )  # same page, other scheme/www/tracking
    assert st.enqueue("https://acme.com/careers/", 1, 1, 1.0) is None


async def test_budget_counts_registrable_domain_across_hosts_and_expires_queue(
    fixture_web,
):
    port, _ = fixture_web
    st = Store(":memory:")
    eng = Engine(st, local_cfg(max_pages_per_domain=3))
    mid = st.add_mission("t", {})
    for i in range(6):
        eng.seed(mid, f"c{i}.test", "fixture", scheme="http", port=port)
    st.commit()
    res = await eng.run()
    per = Counter(
        r[0]
        for r in st.db.execute(
            "SELECT reg FROM crawl_attempts a JOIN crawl_frontier f ON f.url=a.url WHERE a.method='http' AND a.status=200"
        )
    )
    assert max(per.values()) <= 3
    states = Counter(r[0] for r in st.db.execute("SELECT state FROM crawl_frontier"))
    assert (
        states.get("queued", 0) == 0 and states.get("leased", 0) == 0
    )  # nothing left dangling
    assert (
        res.get("expired_budget", 0) > 0
    )  # low-value tasks expired in bulk, not popped one by one
    assert (
        st.count("crawl_frontier") <= 6 * 3 * 3 + 6
    )  # link explosion bounded by budget*3 per domain


async def test_priority_beats_fifo_same_dataset(fixture_web):
    """Same 60 fixture domains, same budget (4 pages). SYNTHETIC scheduler comparison: priority must find >= FIFO and strictly more here."""
    port, _ = fixture_web
    out = {}
    for pol in ("fifo", "priority", "semantic"):
        st = Store(":memory:")
        eng = Engine(st, local_cfg(policy=pol, max_pages_per_domain=4))
        mid = st.add_mission("t", {})
        for i in range(60):
            eng.seed(mid, f"c{i}.test", "fixture", scheme="http", port=port)
        st.commit()
        r = await eng.run()
        out[pol] = (st.count("job_identity"), r["urls_attempted"])
    assert out["priority"][0] > out["fifo"][0], out
    assert out["semantic"][0] >= out["fifo"][0], out
