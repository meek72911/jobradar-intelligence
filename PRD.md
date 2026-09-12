# JobFlow — Apply where you're actually competitive.
Owner: Meek | Status: Draft v2 (positioning locked) | Scope: Personal-first, multi-tenant-ready

Standalone project. No shared code with `ai-software-engineering-assistant`.

## Positioning
Core message: "Apply where you're actually competitive." Never "AI applies to jobs".
Loop: Discover → Match → Tailor → Review → Approve → Apply → Track.
Differentiators: low-competition discovery, competitive matching, facts-only
tailoring, mandatory human approval, application receipts, outcome tracking.
Language: smart matching, application automation, factual tailoring, approval gate,
competitive opportunities, verified applications. Never imply submission without approval.

## Problem
Manually finding, tailoring, submitting across dozens of ATS is slow. Deeper problem:
channel selection — well-known career pages get hundreds of cold applications within hours.
Goal: source roles at low-competition companies (newer/smaller/less-discovered),
tailor resume per role, submit with minimal manual work — reliably and fast.

## Goals
1. Reliability > breadth. Correct submissions to smaller set > broad flaky coverage.
2. Fast enough: detect posting, ready to submit within minutes, not hours/days.
3. Low false-negative tailoring: only real facts from source resume, no fabrication.
4. Auditable: every submission logged (what/when/resume version).
5. Interview conversion over volume: prioritize low applicant competition.
6. Multi-tenant-ready: every per-user path scoped by `user_id` from day one.

## Non-Goals
- No billing/plans/public signup yet. Private (you + few invited) until core loop validated.
- No 50k-company / 19-ATS coverage. Targeted low-competition only.
- No fully autonomous default. Human approval gate mandatory for everyone.
- No LinkedIn/Indeed scraping. Career pages + ATS APIs only.

## Users
Now: Meek. 2-3 resume variants (AI/automation vs finance-adjacent).
Later: few additional users, fully isolated, sharing only company/posting discovery data.

## Core Flow
1. Company sourcing (shared): YC directory by batch, Crunchbase funding, Wellfound, ProductHunt.
2. Discovery (shared): poll job boards (Greenhouse/Lever public APIs; headless fetch otherwise) every 15-30min. Diff vs global `seen` table.
3. Match scoring (per-user): pgvector embed postings vs resume/profile + rule filters.
4. Resume tailoring (per-user): LLM rewrite using only source-resume facts. Diff for review.
5. Approval gate (per-user, mandatory): review diff + intended answers. No skip.
6. Application automation (per-user): Playwright ATS adapter, scoped to user credentials.
7. Receipt & tracking (per-user): timestamp, resume version, fields. Board: Applied → Interviewing → Rejected/Ghosted → Offer.

## Architecture
| Layer | Approach | Scope |
|---|---|---|
| Auth | Supabase Auth | Multi-user day one |
| Sourcing | BullMQ scheduled jobs | Shared/global |
| Discovery | BullMQ per-ATS queues, APIs preferred | Shared/global |
| Data | Supabase Postgres+pgvector; `user_id` on per-user tables only | Split |
| Matching | pgvector + rules, per user | Per-user |
| Tailoring | LLM (OpenRouter) facts-constrained + diff | Per-user |
| Automation | Playwright, one adapter per ATS | Per-user exec, shared code |
| Frontend | Next.js dashboard | Multi-user-capable, single active |
| Backend | FastAPI orchestration | — |
| Queue/cache | BullMQ + Upstash Redis | — |

## ATS Priority
1. Greenhouse — public board API + browser submit.
2. Lever — same pattern.
3. Ashby — growing startup adoption, partial API.
4. Workday — no API, multi-step, last.
Each adapter: field-mapping, login, file upload, shared `company_form_maps` cache.

## Reliability
- Retry max 2, structured failure logs, no silent failures.
- Approval gate = primary reliability/liability control.
- Partial form-fill state to resume, not restart.
- Per-domain rate-limit + jitter.
- Weekly adapter health check on `last_successful_run` per ATS.

## Risks
ToS, AI-resume detection, adapter breakage, multi-user PII/credentials, scope creep.
Mitigations: mandatory gate, reframe-don't-fabricate, isolated adapters + health checks,
encrypted credentials + RLS, billing deferred.

## Phased Roadmap
- Phase 1 (MVP): auth+schema, sourcing, Greenhouse+Lever discovery, matching, diff UI, mandatory gate, MANUAL submit.
- Phase 2: Playwright Greenhouse+Lever submit, tracker+receipts, refine low-competition filter.
- Phase 3: Ashby+Workday, optional inbox parsing.
- Phase 4: referral/insider channel (passive discovery vs drafted outreach TBD, draft-only, no auto-send).
- Phase 5: invite-only multi-user opening. Billing only if wanted. Positioning: "apply where you're actually competitive".

## Open Questions
1. Low-competition signal: team size vs days-since-funding vs days-since-posting?
   Start: `posted<7d AND (size<200 OR funded<180d)`.
2. Cover letters only when ATS requires.
3. Match noise: if approve-rate <20%, filters too loose.
4. Referral: passive vs active — revisit after Phase 1-2.
5. Multi-user: invite-only vs waitlist, monetize or stay personal?
