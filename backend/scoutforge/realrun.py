"""Real-web run over official company domains from a permitted public dataset (yc-oss/api JSON of YC company websites).
Polite by construction: robots.txt honored, 1 request in flight per host, >=1s between requests to a host, small page budget,
no auth/CAPTCHA handling, no paid services. Resumable: state lives in the SQLite file.
  python -m scoutforge.realrun --dataset /tmp/src/yc.json --db real.db --limit 300 --max-seconds 100"""
from __future__ import annotations
import argparse, asyncio, json, os, random, time
from urllib.parse import urlsplit

import psutil

from .engine import Config, Engine
from .store import Store
from .urls import registrable_domain


def load_domains(path: str, limit: int, seed: int = 7) -> list[tuple[str, str]]:
    data = json.load(open(path))
    seen, out = set(), []
    for c in data:
        w = c.get("website") or ""
        h = urlsplit(w).hostname
        if not h or "." not in h:
            continue
        rd = registrable_domain(h)
        if rd in seen:
            continue
        seen.add(rd); out.append((h, c.get("name", "")))
    random.Random(seed).shuffle(out)
    return out[:limit]


async def main_async(a):
    import resource
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(hard, 8192), hard))
    st = Store(a.db)
    first = st.count("discovered_domains") == 0
    cfg = Config(policy=a.policy, concurrency=a.concurrency, per_host=1, per_host_delay=a.host_delay, max_pages_per_domain=a.budget,
                 timeout=a.timeout, max_attempts=2, max_depth=2, max_links_per_page=20)
    eng = Engine(st, cfg)
    if first:
        mid = st.add_mission("Find official careers pages and open engineering roles at YC-backed companies", {"source": "yc-oss/api all.json", "budget": a.budget})
        for h, name in load_domains(a.dataset, a.limit):
            eng.seed(mid, h, "yc-oss/api", name, scheme="https")
        st.commit()
    proc = psutil.Process(); c0 = proc.cpu_times(); io0 = psutil.net_io_counters(); peak = 0
    async def samp():
        nonlocal peak
        while True:
            peak = max(peak, proc.memory_info().rss); await asyncio.sleep(0.5)
    t = asyncio.ensure_future(samp())
    res = await eng.run(max_seconds=a.max_seconds)
    t.cancel(); c1 = proc.cpu_times(); io1 = psutil.net_io_counters()
    res.update(peak_rss_mb=round(peak / 1e6, 1), crawler_cpu_s=round(c1.user + c1.system - c0.user - c0.system, 1),
               net_rx_mb=round((io1.bytes_recv - io0.bytes_recv) / 1e6, 1), net_tx_mb=round((io1.bytes_sent - io0.bytes_sent) / 1e6, 1),
               companies=st.count("company_identity"), companies_verified=st.count("company_identity", "status='verified'"),
               jobs_unique=st.count("job_identity"), jobs_verified_jsonld=st.count("job_identity", "evidence_method='jsonld'"),
               domains_seeded=st.count("discovered_domains"),
               frontier={r[0]: r[1] for r in st.db.execute("SELECT state,count(*) FROM crawl_frontier GROUP BY state")}, synthetic=False)
    print(json.dumps(res))
    if a.out:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "a") as f: f.write(json.dumps(res) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True); ap.add_argument("--db", required=True); ap.add_argument("--limit", type=int, default=300)
    ap.add_argument("--policy", default="priority"); ap.add_argument("--concurrency", type=int, default=100)
    ap.add_argument("--host-delay", type=float, default=1.0); ap.add_argument("--budget", type=int, default=4)
    ap.add_argument("--timeout", type=float, default=8.0); ap.add_argument("--max-seconds", type=float, default=100)
    ap.add_argument("--out", default="")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
