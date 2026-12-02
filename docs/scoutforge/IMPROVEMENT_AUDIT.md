# ScoutForge X - Improvement Audit

Baseline audited: commit `66f3e20` ("scoutforge: fix title cleaner regression").
Scope: the existing crawler (do not rewrite), hardening for production politeness,
correctness, and data quality. Audit method: read of `backend/scoutforge/*.py`,
baseline test run (425 pass / 4 pre-existing fails), synthetic fixture benchmarks,
and one polite real-web run against the YC company dataset.

## What the baseline already did well

- SSRF-safe fetching reusing `app/people/safefetch` (DNS pinning, private-IP refusal).
- Job identity table with first_seen/last_seen semantics on SQLite.
- Fixture-driven engine tests; ~146 pages/s on 500 synthetic domains (1 CPU).
- Read-only stats/jobs/evidence API routes with tests.

## Findings (each mapped to a fix phase)

### F1. Domain identity was naive string comparison (FIXED - Phase 2A, `6dd7686`)
Hosts were compared literally: `www.acme.com` vs `acme.com` and scheme variants
counted as different sites; budgets and stats could be bypassed per-subdomain.
Fix: Public Suffix List (private suffixes) + idna in `scoutforge/urls.py`;
single `registrable_domain` identity used everywhere.

### F2. Robots handling was not RFC 9309 (FIXED - Phase 2B, `6dd7686`)
- Crawl-delay had a hard cap (`skip_crawl_delay_over=300` semantics inverted):
  large site-declared delays were ignored.
- 5xx/429 from robots.txt was not treated as deny-all-after-retry.
- Redirect hops did not re-check robots for the redirect target.
Fix: `scoutforge/robots.py` implements RFC 9309 (longest match, `*`/`$`, 500 KiB
cap, 5xx/429/net-error deny-all after retry, 401/403 deny, other 4xx allow);
`fetcher.HostGate` spaces ALL requests per host (robots + redirect hops included);
redirect targets are re-vetted; private-IP blocks report `blocked:private-ip`.

### F3. Frontier was unbounded FIFO with starvation and no budgets (FIXED - Phase 2C, `9537e66`)
- No URL dedupe across scheme/www/tracking params.
- No per-registrable-domain page budgets; link explosion possible.
- FIFO starved low-priority items forever; no queue bound (memory risk).
Fix: `ukey` UNIQUE dedupe, per-host bounded lists, per-pop aging bonus (0.05),
bulk expiry when a domain budget is exhausted, careers links +0.6 priority,
`max_queue=200000` back-pressure. Synthetic 60-domain comparison (labeled
synthetic): priority found 122 jobs vs FIFO 74 on the same data, fewer requests
(225 vs 261).

### F4. Job trust states: heuristics over-claimed (Phase 3 - IN PROGRESS)
Hand review of 25 real jobs found ~68% precision (17 TP / 8 FP) on the heuristic
path; only JSON-LD jobs looked fully correct, and JSON-LD alone is not proof of an
open vacancy (pages keep stale markup). Plan: explicit trust states
(candidate, structured_observed, active_verified, closed, stale, rejected), raw
evidence + explanation per classification, hand review >=100 of the 219 filtered
real jobs with precision CIs; recall measured separately on a known test set;
target >=95% precision for active_verified or report the actual number.

### F5. Storage: SQLite only, no multi-worker safety (Phase 4 - PENDING)
No transactions around lease/pop, no FOR UPDATE SKIP LOCKED, no heartbeats or
crash recovery. Plan: real PostgreSQL adapter (pgserver for tests), idempotent
upserts preserving first_seen, multi-worker tests, no cross-user exposure.
SQLite stays for dev/benchmarks.

### F6. No JS-render fallback (Phase 5 - PENDING)
Some career pages render jobs client-side. Plan: isolated Playwright/Crawlee
fallback, allowlisted, capacity-limited, SSRF-safe, with HTTP-vs-browser metrics
recorded. Blocker noted: Chromium not installed in the sandbox.

### F7. Discovery depends on one seed dataset (Phase 6 - PENDING)
Only the YC company list seeds missions; yc-oss/api license unconfirmed (must be
checked before any redistribution). Plan: discovery adapters, boards never the
primary source, never invent companies or jobs.

### F8. Benchmarks: needs before/after comparison at scale (Phase 7 - PENDING)
Existing numbers: synthetic ~146 pages/s vs old 144 on 500 domains (1 CPU);
real YC run: 6,409 seeded, 24,039 requests, 19,276 2xx, 8,752 pages, 33-42
pages/s, 4,456 companies, 355 jobs (77 JSON-LD). Plan: 1k/5k/10k/20k fixture
domains before/after plus a sustained polite real-web run; no extrapolation;
the 10-20k domains/hour target is claimed only with a sustained reproducible
benchmark.

## Pre-existing test failures (recorded separately, NOT regressions)
- `tests/test_docs_upload.py` x3: fixtures removed before this work (FileNotFoundError).
- `tests/test_journey.py::test_matching_run_writes_scored_match`: pre-existing assert failure.
Current full suite: 516 passed / these same 4 failed / 5 skipped.

## Hard rules carried through every phase
- No merge to main, no deploy, no paid APIs, no CAPTCHA/auth bypass, no robots violations.
- No synthetic or extrapolated numbers reported as real; fixture results are labeled.
- Repo is public: never commit resumes, personal data, secrets, or crawl DBs
  (`scripts/scoutforge_prepush_check.sh` runs before every push).
