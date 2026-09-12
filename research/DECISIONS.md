# Decision Log (append-only)

## 2026-09-11 — build-all kickoff (Chairman)
- ADOPT lanes A–E as specified; kill list enforced at triage.
- ADOPT Python core + thin TS edges (no rewrite; recorded in prior council).
- ADOPT free-tier-only infra (Oracle free VM + self-hosted Steel path).
- PARK replay build until 10 recorded submits; Red-Team conditions apply.
- KILL auto-send permanently (charter violation).

## 2026-09-11 — build-all complete (Chairman)
- Lane A ADOPTED: JWT/dev-bypass auth on all user routes; 401/403 matrix tested;
  policy-file audit + migration-scope tests green; live RLS adversarial test parked (needs keys).
- Lane C ADOPTED: GH ?content=true/?questions=true, Lever mode=json+epoch-ms fix, Ashby
  form-def capture, status blocks, HN parser, Workday cxs poller (limit-20 + unsafe-page
  abort bugs caught by tests, fixed). Workday capped to in-DB companies per council amendment.
- Lane B ADOPTED: fabcheck gate enforced in tailor route (422) + pretailor worker;
  interview metric endpoint; calibration hook with PRD defaults.
- Lane D ADOPTED: ActionCache, ReplayRecorder footing (full replay stays PARKED per backlog);
  REAL Chromium E2E vs local fixture PASSED (first true browser verification).
- Lane E ADOPTED: GET /matches/{id} (ownership-checked), instant pre-tailored diff on review,
  tailor-all-pending on feed, 422 surfacing in gate UI.
- Verify: 90 pytest passed + 1 env-skipped; tsc clean; next build 8/8; all dashboard routes 200.

## 2026-09-12 — advance-level test/build pass (Chairman)
- ADOPTED: ruff bound to py39 (UP007/UP045 would emit 3.10 syntax that crashes
  FastAPI annotation evaluation at import — caught live, pinned in ruff.toml).
- ADOPTED: MiniDB harness (real query semantics) + journey contracts; fixed 2 genuine
  robustness bugs found by fuzz (Lever epoch trash, team_size type coercion).
- ADOPTED: real-Chromium E2E for ALL 4 adapters vs local fixtures (4/4 PASS).
- ADOPTED: CI (pytest+coverage gate 85 + ruff + tsc + oxlint + build), oxlint in dashboard.
- Coverage 89% (up from 71%). Fuzz suite guards every parser/normalizer.

## 2026-09-12 — production-readiness council audit (Chairman)
- P0 FIXED: CORS middleware (env-driven origins) — verified via preflight.
- P0 FIXED: blocking time.sleep in async workers -> async throttle (7 call sites).
- P0 FIXED: dashboard had zero auth — added Supabase sign-in (/login), session gate
  on (dash) layout, Bearer on all API calls, dev fallback preserved.
- P1 DONE: backend Dockerfile (py3.12 + chromium) + compose api service + startup
  env check (warns, never crashes); .env.example covers JWT/CORS/API-URL.
- Smoke: API boots, CORS preflight 200, unauthed 401, no-env DB routes 500 with clear
  SupabaseException (expected until keys provisioned).
- REMAINING (not code): provision Supabase + apply migrations, create .env, warm
  browser sessions, embeddings wiring, interview-rate data. See BACKLOG.

## 2026-09-12 — JOBFLOW final improvement plan build (Chairman)
- Positioning locked (items 1-4, 50-52): PRD + README + landing speak
  "Apply where you're actually competitive"; auto-apply language removed.
- Landing evolved, not redesigned (5-10): new hero copy, workflow mockup replaces
  generic stats (11-14), fictional 10k/4.8 metrics deleted (53), verified CI metrics
  strip added (55), trust section (46-47), 7-step workflow (56-57).
- Approval signature (15-20): APPLICATION READY panel copy in review; "nothing
  submits until you approve" on review + gate; no auto-submit implication anywhere.
- Low-competition + matching UX (21-26): opportunity cards with score/competition/
  freshness/readiness + Save; WHY-THIS-MATCH data via reasons_json.
- Review rebuilt (30-32): JOB / APPLICATION REVIEW / VERIFIED FACTS / INTENDED
  ANSWERS + Reject + Approve & Submit.
- Approvals inbox (38-41): /approvals + nav badge count.
- Tracker funnel (42-45): funnel + invites/100 + submission success + response rate.
- Three.js kept + narrativized (58-62): signals converge on match-beacon; weak-device
  static fallback; light-mask readability.
- Foundations first (66-69): migration 004 (saved status), JWT/RLS tests re-green.
- Validation (70-75): harness 4/4 PASS with latencies; 50-app protocol frozen with
  pass/fail bars. Backend untouched architecturally (80) — only +PATCH match status
  and +funnel endpoints (26 routes).

## 2026-09-12 — Supabase LIVE (Chairman)
- Migrations applied via direct Postgres (found + fixed 000-ordering bug:
  vector columns need the extension first; added 000_extensions.sql).
- Live proof on production Supabase: matching wrote score 0.974; feed + funnel
  served real rows over ES256 JWT; cross-user feed 403.
- Auth hardened mid-session: Supabase issues ES256 (JWKS), not HS256 — auth.py now
  verifies both with issuer pinned to this project; foreign-issuer test added.
- Settings no longer auto-loads ../.env (would leak real keys into pytest).
- RLS adversarial proof: 8/8 per-user tables — B blocked, A reads own. Zero leaks.
- Demo rows cleaned; test users + 1 demo company/2 postings kept. Tmp tokens destroyed.
- REMAINING: rotate service_role + DB password (both in chat); provision anon/JWT
  into prod envs; embeddings; warm sessions; 50-app sprint.

## 2026-09-12 — FINAL MASTER PLAN build (Chairman)
- P1 ADOPTED: source_registry/health/circuit/conditional-cache/robots lib + 7 tests.
- P2 ADOPTED: ATS detect registry, sitemap + JSON-LD extraction, canonical keys,
  verification states, content-hash versioning + 8 tests.
- P3 ADOPTED: freshness/quality/competitiveness/competition/momentum/opportunity
  (exposed components) + triage + morning brief + 8 tests.
- P4 ADOPTED: selective council (router/rules-fast-full, 6 advisors, blind review,
  chairman with safety caps + poor-fit floor, budget+cache) + 8-case golden evals
  enforced by test. Two engine bugs found by golden (cap order, specificity default).
- P5 ADOPTED: outcome learning (source effectiveness, personal ranking with
  min-sample guard) + watch/skip triage w/ why-not + watchlist + brief/analytics
  routes + feed decisions UI + brief card.
- Schema: 005_discovery_intel (16 tables) + 006_match_decisions (watch/skipped).
  RLS policies + audit extended. 30 routes. 167 pytest, 91% coverage.

## 2026-09-12 — AI-native layers build (Chairman)
- Slice 1 SHIPPED: receipts preflight + UNIQUE(application_id) backstop (live),
  invites RLS deny-by-default (live, verified zero policies), auth on 6 trigger
  routes (stale test fixed, not deleted).
- Runner SHIPPED: workflow_runs/node_traces + generic lib + /runs routes (mountedin main); canonical duplicate rule = receipts-first, run-dedupe second;
  runs submit node reuses dispatch_submit + shared receipt writer (no forked logic).
- Policy/tools/context/twin SHIPPED as libs (63 tests): gate-as-policy#1,
  submit requires approval_gate, compiler strips credentials + injected
  instructions, twin backfill heuristic. Integration deferred to prep-graph slice.
- Migration 009 applied LIVE: 7 tables verified, invites locked, unique guard on.
- 268 pytest green, 87% coverage (above gate), ruff/tsc/build clean. 45 routes.

## 2026-09-12 — Job Acquisition Engine build (Chairman)
- 3 agents, strict file ownership, zero merge conflicts. Full suite green on merge.
- Engine: providers (6) + router (cost-aware) + budgets/concurrency + discovery
  (robots/sitemap/RSS/ATS-signatures) + canonical URLs + adaptive selectors +
  repair proposals (never writes config) + normalize/provenance + verify taxonomy +
  dedupe/merge + change events + freshness tiers + pipeline orchestration +
  SourceProfiles with learning.
- Caught in integration: provider/normalizer contract mismatch (fixed at boundary),
  canonical param-case folding (preserved — safer dedup), py39 union crash.
- Fuzz-style gap tests added; golden acquisition fixtures enforce no-regression.
- Migration 010 live (source_adapters + 6 posting columns + policy).
- 367 pytest, 85% at gate. No new frameworks, no new services.

## 2026-09-12 — first live discovery (Chairman)
- Root cause of empty feed: discovery never ran (no companies, no triggers).
- Live results: GH 675 + Lever 200 + Ashby 361 = 1,236 postings, all status ok.
- Fixed en route: Ashby form_def leaking into postings upsert (PGRST204);
  per-posting writes too slow (10-min timeout) -> bulk upserts + bulk versioning.
- Killed a stuck 3-hour-old worker hogging the API port; added bulk path + MiniDB
  list-upsert support with tests.
- Dead tokens removed (demoacme), Perplexity corrected to ashby/perplexity.
- Demo profile broadened (Engineer/all-locations) -> 46 real matches in feed.
- Still missing: 008 columns were applied late (caught by status blocks working
  as designed); Workday tenant discovery still manual.

## 2026-09-12 — remaining profile gaps closed (Chairman)
- PDF/DOCX/TXT upload pipeline (pypdf + python-docx, 5MB cap, encrypted/image-only
  rejected, control-char sanitized) + per-job variant creator (snapshots gate-passed
  diffs, no new LLM call) + migration 011 (open slug keys).
- Fixtures committed (real PDF/DOCX binaries); 6 new tests.
