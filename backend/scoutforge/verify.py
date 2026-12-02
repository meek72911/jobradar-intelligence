"""Polite live verification of candidate jobs: fetch each job's own apply URL (robots-aware,
SSRF-safe, 1 request per host per second) and let the trust-state hooks classify it.
Resumable: already-fetched URLs stay 'done' in the verify DB; re-run until the queue drains.

Usage: python3 -m scoutforge.verify --jobs ~/work/data/review_list.json --db ~/work/data/verify_jobs.db --max-seconds 75
"""
from __future__ import annotations
import argparse
import asyncio
import json

from .engine import Config, Engine
from .store import Store


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--max-seconds", type=float, default=75.0)
    ap.add_argument("--concurrency", type=int, default=100)
    a = ap.parse_args()

    jobs = json.load(open(a.jobs))
    st = Store(a.db)
    mid_row = st.db.execute("SELECT id FROM research_missions WHERE objective='verify' LIMIT 1").fetchone()
    if mid_row:
        mid = mid_row[0]
    else:
        mid = st.add_mission("verify", {"source": a.jobs})
        for j in jobs:
            st.upsert_job(j["job_id"], j.get("company_id") or "co_verify", j["title"], j.get("location", ""),
                          j["apply_url"], j.get("source_url", ""), j.get("method", "link-heuristic"))
            st.enqueue(j["apply_url"], mid, 0, 1.0, "verify")
        st.commit()

    eng = Engine(st, Config(concurrency=a.concurrency, per_host=1, per_host_delay=1.0,
                            max_pages_per_domain=len(jobs), max_depth=0,   # only the URLs we seeded, no link expansion
                            conditional=False,                             # re-classification runs need the body, not a 304
                            min_revisit=1e15))                              # never schedule a revisit
    res = asyncio.run(eng.run(max_seconds=a.max_seconds))
    done = st.db.execute("SELECT count(*) FROM crawl_frontier WHERE state IN ('done','failed')").fetchone()[0]
    total = st.db.execute("SELECT count(*) FROM crawl_frontier").fetchone()[0]
    states = st.db.execute("SELECT trust_state, count(*) FROM job_identity GROUP BY trust_state").fetchall()
    print(json.dumps({"attempted": res.get("urls_attempted"), "queue_done": done, "queue_total": total, "trust": dict(states)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
