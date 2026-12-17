# ScoutForge X: results so far (branch feature/scoutforge-x, local only, not pushed)

Hardware: 1 vCPU, ~2 GB RAM, Python 3.10, Linux. Real-web source: yc-oss/api all.json (public list of 6,409 YC company websites).

## Real web (not synthetic)
- Seeded 6,409 distinct company domains. Polite settings: robots.txt honored, 1 in-flight request per host, 1 s between requests to a host, 4 pages per domain max.
- Across the real run chunks (raw lines in results/real_yc_runs.jsonl): 24,039 HTTP requests logged (14,801 were robots.txt), 19,276 got a 2xx answer.
- Measured per chunk: 33-42 pages/s while crawling (CPU bound at about 1 core), p95 latency 1.5-1.7 s, peak RSS 374-513 MB.
- Companies identified 4,456, 3,998 with name evidence; 355 unique job records (77 from JSON-LD structured data, rest from link heuristics).
- Manual precision sample (25 random jobs): 17 real vacancies (5 with messy titles), 8 wrong (job-board domains, category pages, marketing pages, one job from another company). Precision about 68% overall; the 6 JSON-LD jobs in the sample were all correct. The link heuristic is the weak part.
- 62k low-value queued links were never fetched (created before a per-domain cap was added).

## Fixture benchmarks (SYNTHETIC, local fake sites with exact answer key; unit/regression only)
- 500 domains: new engine 146 pages/s vs existing SafeFetcher 16 threads 144 pages/s (tie, CPU bound). Recall 0.87 vs 0.76, precision 1.0 both.
- Crash/resume, robots, SSRF, conditional 304, change detection tests: 26 pass (tests/sfx).

## Baseline for existing suite
425 pass, 4 fail before changes (3 need the removed resume fixtures, 1 old scoring test).

## Not done yet
Browser fallback (no Chromium installed), Postgres migration 012 and API route, scale runs to 20k, optimization before/after table, independent QA pass, charts, full-hour run.
