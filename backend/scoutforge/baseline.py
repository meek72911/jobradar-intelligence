"""Experiment A: the existing JobRadar fetch layer (app.people.safefetch.SafeFetcher: sync, stdlib, one request at a time)
driven over the same fixture web with the same extractor, BFS order and per-domain page budget.
Only the loopback/port guards are patched (fixtures live on 127.0.0.1); every other guard and the robots logic are unchanged.
  python -m scoutforge.baseline --domains 100 --min-interval 0 --threads 1"""
from __future__ import annotations
import argparse, json, os, time, types
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import psutil
from app.people import safefetch as sf

from .bench import score_extraction, start_server
from .extract import extract
from .identity import company_id, job_id
from .store import Store
from .urls import canonicalize, is_crawlable_path, same_site


def crawl_domain(fetcher, store, home, budget, lock_store):
    q, seen, n, res = deque([home]), {home}, 0, dict(pages=0, ok=0, jobs=0)
    host = urlsplit(home).netloc
    while q and n < budget:
        u = q.popleft(); n += 1
        r = fetcher.get(u); res["pages"] += 1
        if not r.ok:
            continue
        res["ok"] += 1
        ex = extract(u, r.text)
        for au, _ in ex.links:                       # FIFO / BFS in document order, no scoring
            if same_site(u, au) and is_crawlable_path(au) and au not in seen:
                seen.add(au); q.append(au)
        with lock_store:
            cid = company_id(host.split(":")[0])
            store.upsert_company(cid, host.split(":")[0], ex.company_name, "candidate")
            for j in ex.jobs:
                store.upsert_job(job_id(cid, j.title, j.location, j.apply_url), cid, j.title, j.location, j.apply_url, u, j.method)
    return res


def main():
    import threading
    ap = argparse.ArgumentParser()
    ap.add_argument("--domains", type=int, default=100); ap.add_argument("--min-interval", type=float, default=1.0)
    ap.add_argument("--threads", type=int, default=1); ap.add_argument("--budget", type=int, default=8)
    ap.add_argument("--port", type=int, default=8768); ap.add_argument("--out", default="")
    a = ap.parse_args()
    srv = start_server(a.port, a.domains)
    # fixture-only patches: allow loopback + non-standard port
    sf.resolve_public = lambda host: "127.0.0.1"
    orig = sf.validate_url
    def vu(url):
        sp = urlsplit(url); path = (sp.path or "/") + ("?" + sp.query if sp.query else "")
        return sp.scheme, sp.hostname, sp.port or 80, path
    sf.validate_url = vu
    f = sf.SafeFetcher(min_interval=a.min_interval)
    store = Store(":memory:"); lock = threading.Lock()
    homes = [f"http://c{i}.test:{a.port}/" for i in range(a.domains)]
    proc = psutil.Process(); c0 = proc.cpu_times(); t0 = time.perf_counter(); peak = 0
    tot = dict(pages=0, ok=0)
    def work(h):
        return crawl_domain(f, store, h, a.budget, lock)
    with ThreadPoolExecutor(a.threads) as ex:
        for r in ex.map(work, homes):
            tot["pages"] += r["pages"]; tot["ok"] += r["ok"]
            peak = max(peak, proc.memory_info().rss)
    el = time.perf_counter() - t0; c1 = proc.cpu_times(); srv.terminate()
    out = dict(experiment="A-baseline-existing-safefetch", synthetic=True, domains=a.domains, threads=a.threads, min_interval=a.min_interval,
               elapsed_s=round(el, 2), http_requests_logged=f.request_count, pages_attempted=tot["pages"], pages_ok=tot["ok"],
               pages_per_s=round(tot["pages"] / el, 1), domains_per_hour_measured_rate=round(a.domains / el * 3600),
               peak_rss_mb=round(peak / 1e6, 1), crawler_cpu_s=round(c1.user + c1.system - c0.user - c0.system, 2),
               jobs_unique=store.count("job_identity"), **score_extraction(store, a.domains))
    if a.out:
        os.makedirs(os.path.dirname(a.out), exist_ok=True); open(a.out, "w").write(json.dumps(out, indent=1))
    print(json.dumps(out))


if __name__ == "__main__":
    main()
