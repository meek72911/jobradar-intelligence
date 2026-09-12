# JobFlow — Apply where you're actually competitive.

Personal-first, multi-tenant-ready job application automation. See `PRD.md` for spec.

> "I built an approval-controlled job application automation platform that
> discovers lower-competition opportunities, scores how competitive a candidate
> is, performs facts-only resume tailoring, and automates ATS submission only
> after explicit user approval."

**Thesis:** Discover low-competition opportunities. Match them against real
experience. Tailor without inventing facts. Review everything. Approve once.
Automate the repetitive work. Track the outcome.

**Stack:** Next.js, React, TypeScript, FastAPI, PostgreSQL, pgvector, Supabase
Auth, RLS, Redis, BullMQ, Playwright, OpenRouter, Docker, CI/CD, automated testing.

**Hard problems solved here:** ATS differences (4 adapters, 4/4 Chromium E2E),
per-domain throttling, retry-with-resume form state, cross-user authorization
(JWT + RLS, adversarially tested), fabrication prevention (zero-tolerance gate),
mandatory approval enforcement (server-side 403s), per-application receipts,
background job queues.

## Verified snapshot (v1.0-product-complete)

45 API routes · 124 pytest (116 + 8 browser E2E) · 87% coverage · 4/4 Chromium
adapter E2E · 22/22 production build · 18 dashboard routes · 0 fabrication tolerance.


## Quickstart (Phase 1 MVP — manual submit)

1. `cp .env.example .env` — fill Supabase + Upstash + OpenRouter keys.
2. `docker compose up -d` — local Postgres+pgvector + Redis (dev). Prod uses Supabase + Upstash.
3. Apply SQL: `supabase/migrations/*.sql` then `policies.sql` in Supabase SQL editor.
4. Backend: `cd backend && set -a; source ../.env; set +a && uvicorn app.main:app --reload` (env must be exported; Settings never auto-loads files)
5. Dashboard: `cd dashboard && npm install && npm run dev`
6. Run workers via API: `POST /sourcing/run`, `POST /discovery/run/greenhouse`, `POST /matching/run`.

## Structure
- `supabase/` — shared tables (no user_id) vs per-user tables (user_id + RLS).
- `backend/` — FastAPI orchestration + BullMQ workers.
- `dashboard/` — Next.js feed → review (mandatory gate) → tracker.
- `adapters/` — Phase 2+ Playwright submitters (stubs in Phase 1).
- `queues/` — BullMQ definitions per ATS, 15-30min, per-domain throttle.
- `scripts/` — adapter healthcheck.

## Phases
Phase 1 manual submit → Phase 2 Greenhouse/Lever auto → Phase 3 Ashby/Workday+inbox → Phase 4 referral → Phase 5 invite-only.
