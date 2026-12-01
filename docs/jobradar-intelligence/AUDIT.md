# Architecture audit (available codebase: JobFlow, github.com/meek72911/meek-job-automation-)
Status: the original JobRadar (Go backend, JSON API, Flutter client) was not accessible: no repo of that name exists on the connected GitHub account (meek72911) and the user confirmed they do not have it. JobFlow is NOT assumed to be JobRadar; it is the only available codebase, so all work is additive on a local feature branch. Nothing was overwritten or migrated.

1. Exists: FastAPI backend (acquisition, adapters, routes, workers), Next.js 15 dashboard, Supabase migrations, Playwright ATS submit adapters, evals.
2. Runs: backend boots in dev-bypass mode. Baseline tests (clean env, no SUPABASE vars): 393 passed, 5 skipped, 1 failed (`tests/test_journey.py::test_matching_run_writes_scored_match`, competition 0.6 vs expected <0.4; pre-existing on untouched HEAD, not changed).
3. Connectors: Greenhouse, Lever, Ashby, Workday fetchers, sitemap and JSON-LD providers. Live public APIs for Greenhouse/Lever/Ashby verified reachable on 2026-12-02.
4. Reusable: normalize/dedupe/canonical_url, robots parser, company_graph, per-domain throttle, router pattern, dashboard design tokens.
5. Gaps: no people/contact/evidence storage, no SSRF guard, no identity matcher, storage needs live Supabase.
6. Preserve: approval-gated submit, fabcheck, existing routes/tests, shared-vs-per-user data split.
7. Smallest change: additive package `backend/app/people`, one `include_router` line, one dashboard page + one nav link, no edits to existing logic.
