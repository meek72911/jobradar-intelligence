"""Reproducible benchmark runner against the local fixture web (SYNTHETIC) with exact ground truth.
  python -m scoutforge.bench --domains 200 --policy priority --concurrency 64 --out results/x.json"""
from __future__ import annotations
import argparse
import asyncio
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

import psutil

from . import __version__
from .engine import Config, Engine
from .fixtures import jobs_of, kind, TITLES
from .store import Store


def start_server(port: int, n: int):
    p = subprocess.Popen([sys.executable, "-m", "scoutforge.fixtures", "--port", str(port), "--domains", str(n)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    import socket
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close(); return p
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("fixture server failed to start")


def score_extraction(store: Store, n: int) -> dict:
    """Precision/recall of (domain,title) pairs vs fixture ground truth. recall_reachable excludes robots-blocked and JS-shell domains."""
    found = {}
    for dom, title, status in store.db.execute("SELECT c.domain, j.title, j.status FROM job_identity j JOIN company_identity c ON c.company_id=j.company_id"):
        found.setdefault(dom.split(":")[0], set()).add(title)
    tp = fp = fn = fn_reach = tot_reach = 0
    for i in range(n):
        d = f"c{i}.test"
        truth = {t for t, _ in jobs_of(i)}
        got = found.get(d, set())
        tp += len(truth & got); fp += len(got - truth); fn += len(truth - got)
        if kind(i) not in ("norobots_careers", "js"):
            tot_reach += len(truth); fn_reach += len(truth - got)
    return dict(true_pos=tp, false_pos=fp, false_neg=fn, precision=round(tp / max(1, tp + fp), 4), recall=round(tp / max(1, tp + fn), 4),
                recall_reachable=round(1 - fn_reach / max(1, tot_reach), 4))


async def run(args) -> dict:
    port = args.port
    srv = start_server(port, args.domains)
    proc = psutil.Process()
    db = args.db or ":memory:"
    fresh = not (args.resume and db != ":memory:" and os.path.exists(db))
    if db != ":memory:" and os.path.exists(db) and fresh:
        os.remove(db)
    store = Store(db)
    cfg = Config(policy=args.policy, concurrency=args.concurrency, per_host_delay=args.host_delay, max_pages_per_domain=args.budget,
                 allow_private=True, allow_any_port=True, suffix_map={".test": "127.0.0.1"}, conditional=True, timeout=args.timeout)
    eng = Engine(store, cfg)
    if fresh:
        mid = store.add_mission("bench", {"synthetic": True})
        for i in range(args.domains):
            eng.seed(mid, f"c{i}.test", "fixture", scheme="http", port=port)
        store.commit()
    cpu0 = proc.cpu_times(); t0 = time.time(); peak = [0]
    async def sampler():
        while True:
            peak[0] = max(peak[0], proc.memory_info().rss); await asyncio.sleep(0.2)
    st = asyncio.ensure_future(sampler())
    res = await eng.run(max_seconds=args.max_seconds)
    st.cancel()
    cpu1 = proc.cpu_times()
    srv.terminate()
    res.update(score_extraction(store, args.domains))
    res.update(peak_rss_mb=round(peak[0] / 1e6, 1), crawler_cpu_s=round((cpu1.user + cpu1.system) - (cpu0.user + cpu0.system), 2),
               companies_verified=store.count("company_identity", "status='verified'"), companies_total=store.count("company_identity"),
               jobs_unique=store.count("job_identity"), jobs_verified_jsonld=store.count("job_identity", "evidence_method='jsonld'"),
               frontier_states={r[0]: r[1] for r in store.db.execute("SELECT state,count(*) FROM crawl_frontier GROUP BY state")},
               synthetic=True, label="SYNTHETIC local fixtures on loopback; fixture server shares the same CPU")
    res["config"] = {k: v for k, v in cfg.__dict__.items() if k not in ("browser", "suffix_map")}
    res["env"] = dict(python=platform.python_version(), os=platform.platform(), cpus=os.cpu_count(), ram_gb=round(psutil.virtual_memory().total / 1e9, 2),
                      scoutforge=__version__, domains=args.domains)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domains", type=int, default=200); ap.add_argument("--policy", default="priority")
    ap.add_argument("--concurrency", type=int, default=64); ap.add_argument("--host-delay", type=float, default=0.0)
    ap.add_argument("--budget", type=int, default=8); ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--timeout", type=float, default=10.0); ap.add_argument("--max-seconds", type=float, default=None)
    ap.add_argument("--db", default=""); ap.add_argument("--out", default="")
    ap.add_argument("--resume", action="store_true", help="continue an existing --db instead of starting over (chunked long runs)")
    a = ap.parse_args()
    r = asyncio.run(run(a))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True); Path(a.out).write_text(json.dumps(r, indent=1))
    print(json.dumps(r, indent=1))


if __name__ == "__main__":
    main()
