# ScoutForge X (feature branch, not merged, not deployed)

Code: `backend/scoutforge/`. API: `backend/app/routes/scoutforge.py` (read-only, auth required). Migration: `supabase/migrations/012_scoutforge.sql`. Tests: `backend/tests/sfx/`.

## Reproduce (from `backend/`, Python 3.10+)
```
pip install -r requirements.txt pytest pytest-asyncio psutil aiohttp
# tests (clean env: do not export SUPABASE_*)
env -u SUPABASE_URL python3 -m pytest tests/sfx -q
env -u SUPABASE_URL python3 -m pytest -q          # full suite; 4 known failures, see below

# synthetic benchmarks on local fake sites (regression only, NOT public-web numbers)
python3 -m scoutforge.bench --domains 500 --concurrency 128 --out /tmp/engine_500.json
python3 -m scoutforge.baseline --domains 500 --min-interval 0 --threads 16 --out /tmp/base_500.json

# real-web run (polite: robots.txt honored, 1 request in flight per host, 1 s gap, 4 pages per domain)
curl -sSL -o /tmp/yc.json https://yc-oss.github.io/api/companies/all.json
python3 -m scoutforge.realrun --dataset /tmp/yc.json --db /tmp/real.db --limit 300 --max-seconds 80
# re-run the same command to resume from the saved queue

# migration check (embedded Postgres): pip install pgserver, then run 012_scoutforge.sql twice
```

## Known bugs / unfinished
- Existing suite: 4 failures predate this work (3 need resume fixtures removed for privacy, 1 old scoring threshold test).
- Real-web precision measured by hand once (25 jobs): about 68% before the filter; the filter was only re-applied offline, not re-sampled. results/real_jobs_with_sources.csv is the PRE-filter list (355 rows).
- No sustained 1-hour run; real runs were in about 100 s chunks. No clean domains/hour figure.
- Real run counted every hostname; some domains were hit via redirects/subdomains, so "distinct domains" needs a registrable-domain recount.
- Heuristic job extraction is weak; only JSON-LD jobs are labeled verified.
- Browser fallback not implemented (hook exists, no Chromium tested). No LLM planner (Research Mission Planner) or discovery adapters beyond the YC dataset. No Postgres store adapter (engine writes SQLite; Postgres schema only). Revisit scheduler only tested on fake sites.
- Independent QA pass, optimization before/after table, charts, 10k-20k scale runs not done.
- yc-oss/api data license not confirmed.
