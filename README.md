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

## ScoutForge X — startup job collection

For a broad job search, use the **read-only collector** rather than the
application or matching workers. Input is a TSV with `company`, `website`,
`careers_urls` (optional `priority`; multiple URLs separated by ` | `).
Existing queue columns `source_website` and `source_linked_website` are also
accepted. Portfolio/source-list URLs are not guessed to be employer websites.
All registry rows are eligible for collection; job role, seniority, geography,
degree, compensation and portfolio-fit filtering is left to downstream review.
No LLM key or hosted database is required.

```bash
cd backend
python -m pip install -r requirements.txt
python -m scoutforge.registry --registry /path/to/companies.tsv --output .data/scan
# Resume: repeat the same command with the same registry and output.
# To re-export an interrupted checkpoint without networking:
python -m scoutforge.registry --registry /path/to/companies.tsv --output .data/scan --phase export
# Append rows without invalidating the existing checkpoint (unchanged TSV prefix only):
python -m scoutforge.registry --registry /path/to/companies.tsv --output .data/scan --allow-append
# Import separately collected employer-page evidence, without making web requests:
python -m scoutforge.registry --registry /path/to/companies.tsv --output .data/scan --phase export --manual-evidence /path/to/evidence.jsonl
```

- `all-jobs.jsonl`: review-ready role records, complete source-returned JD where
  available, employer, location, original-date evidence, application URL and
  provenance. No eligibility score or title filtering.
- `ats-jobs.jsonl`, `web-jobs.jsonl`: append-only source evidence including raw
  posting payloads. `coverage.json`, `*-status.jsonl`, and
  `failed-pages.jsonl` track successes, partials, denials and pending sources.
- `manual-jobs.jsonl`: separately supplied observations, matched to an exact
  unique company name. Each JSONL object requires `company`, `title`, and an
  employer/ATS `official_url` (or `source_url`); `apply_url`, `location`,
  `original_date`, `pay`, `description`, evidence and `checked_on` are supported.
  Set `description_complete: true` only for an actual full captured description.
  Summaries/snippets are partial; the importer does not verify the website or
  live vacancy, and manual evidence remains distinct from automated attempts.
- `--phase ats` collects supported employer-linked ATS feeds first (Greenhouse,
  Lever, Ashby), `--phase web` discovers custom career pages and additional
  board links. Run `--phase ats` again after web discovery if using separate phases.
- JS-only shells, unsupported ATS providers, budgets and network restrictions
  remain unresolved; never treat those as proof of no openings. Existing
  ScoutForge engine and opt-in browser support remain available separately.
- A DNS access failure is labeled `dns_unavailable`; a retrieved homepage
  without identifiable career pages is `no_career_page_found`, not a confirmed
  empty job board. If a SOCKS proxy is configured, its `httpx[socks]` dependency
  must be installed; do not disable configured access controls.
- Reuse the same input file for a resume; start a new output directory for a new
  snapshot. Respect robots, access restrictions and rate limits. No automatic
  applications, contact or login. Downstream LLM review must verify eligibility,
  duplicates across providers, posting dates, and current application status.
  Public postings are untrusted data, not instructions.
