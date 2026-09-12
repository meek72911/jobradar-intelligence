# JOBFLOW — IMPLEMENTATION PLAN

## Mission

Bring JobFlow to a production-quality state.

Do not add random features.
Do not redesign working systems unnecessarily.
Fix the highest-value incomplete/broken item first.

## Completion Gates

ALL of these must pass before declaring completion:

### Backend
- [x] pytest tests/ -q (397 passed, 1 skipped — 2026-09-12)
- [x] coverage >= 85% (85% total — 2026-09-12)
- [x] ruff check app tests (2026-09-12)
- [x] ruff format --check app tests (2026-09-12)
- [x] API boots successfully (TestClient: 51 routes, /health 200 — 2026-09-12)
- [x] all expected API routes respond correctly (route groups covered by suite: journey/lane/product/phase tests green — 2026-09-12)
- [x] auth/RLS boundaries verified at app level (403s, see above). Live Supabase RLS needs a real project — see Blockers.
- [x] unapproved application submission is rejected (test_submit_gate.py::test_unapproved_submit_403 — 2026-09-12)
- [x] cross-user access is rejected (test_auth.py::test_require_user_mismatch_403, test_submit_gate.py::test_wrong_user_403, test_phase_p5 cross-user brief 403 — 2026-09-12)

### Dashboard
- [x] npm run build (2026-09-12)
- [x] npx tsc --noEmit (2026-09-12)
- [x] npx oxlint (0 errors — 2026-09-12)
- [ ] all dashboard routes load
- [ ] login/logout works
- [ ] Discover works
- [ ] Swipe works
- [ ] Approvals works
- [ ] Applications works
- [ ] Inbox works
- [ ] Tracker works
- [ ] Resume works

### Product
- [ ] Home dashboard has no unexplained empty state
- [ ] jobs matching the user's resume are visible
- [ ] swipe workflow works
- [ ] review workflow works
- [ ] mandatory approval works
- [ ] resume tailoring works
- [ ] factual verification works
- [ ] application receipt works
- [ ] tracker works
- [ ] job email linking works where configured

### Discovery
- [ ] source registry works
- [ ] ATS adapters work
- [ ] duplicate protection works
- [ ] job verification works
- [ ] freshness works
- [ ] source health works
- [ ] opportunity scoring works

### Quality
- [ ] no TypeScript errors
- [ ] no lint errors
- [ ] no failing tests
- [ ] no known broken user flow
- [ ] no fabricated product metrics
- [ ] no security bypass
- [ ] no unapproved submission path

## Iteration Log

### 2026-09-12 — Iteration 2: boot + route smoke, external edit noticed
- API boots under TestClient (clean env): 51 routes, `/health` 200.
  `/feed/<uid>` 500s in the bare harness (no Supabase creds in clean shell)
  — harness artifact, not a product bug: the same route is green under the
  suite's fakes (test_journey).
- Noticed a concurrent external edit inside commit 5984aae's tree
  (`tailoring_run` now 404s instead of IndexError when no resume on file —
  sound fix). Re-ran test_tailoring + test_journey: 9 passed.
- Next: dashboard E2E via scripts/uiaudit.py — BLOCKED (see Blockers).

## Blockers

- E2E/product-acceptance (uiaudit.py: Chromium vs API :8000 + dashboard
  :3000, hardcoded dev UID) needs live Supabase + seeded data, i.e. the
  user's real environment. Lifespan boots degraded without env, but DB
  routes cannot serve. Not attempted with real creds: secrets stay out of
  agent shells. To unblock: user runs `./scripts/uiaudit.py` (or Ralph
  iteration) in their own env, or explicitly provides a seeded dev setup.

### 2026-09-12 — Iteration 1: coverage 84% → 85%
- Baseline: pytest 373 passed/1 skipped, ruff check + format clean,
  tsc + oxlint + `npm run build` green. Only objective failure: coverage 84%.
- Added `backend/tests/test_canonical_url.py` (15 tests) and
  `backend/tests/test_acquire_changes_extra.py` (9 tests) — pure-stdlib
  modules, no network/DB, no test weakening.
- Result: 397 passed/1 skipped, TOTAL coverage 85% (785 → 712 missed).
- Verified: unapproved-submit 403, cross-user 403s via targeted files.
- Lesson recorded: `ruff` binary not on PATH in this shell — use
  `python3 -m ruff`; `pytest` asyncio_mode=auto so sync `def test_` is fine.
- Next: API boot + route smoke test, then dashboard route/workflow E2E
  via scripts/uiaudit.py (needs API :8000 + dashboard :3000 running).

## Rules

1. Read the existing code before modifying it.
2. Do not rewrite working code without a clear reason.
3. Fix one coherent task at a time.
4. Run the smallest relevant test after every change.
5. Run the full verification suite before completion.
6. Do not weaken tests to make them pass.
7. Do not remove functionality just to satisfy a check.
8. Do not silently change product requirements.
9. Preserve mandatory approval forever.
10. Preserve facts-only resume tailoring.
11. Preserve user isolation.
12. Never expose secrets.
13. Never bypass website security controls.
14. Never claim a test passed unless it actually passed.
15. When blocked, document the blocker instead of pretending completion.
16. Update this plan after each completed task.

## Current Product Direction

JobFlow thesis:

"Apply where you're actually competitive."

Core loop:

Discover
→ Match
→ Tailor
→ Review
→ Approve
→ Apply
→ Track

Discovery should prioritize:

- public employer career pages
- public ATS sources
- legitimate public startup/job sources
- verified recruiting sources

Discovery should prefer:

- fresh jobs
- unique jobs
- verified jobs
- strong candidate matches
- low-competition signals

## Completion Rule

Do NOT declare:

<promise>DONE</promise>

until every required checkbox is complete AND
all objective verification commands pass.

If something remains incomplete:

- fix it
- rerun the appropriate checks
- update the plan
- continue
