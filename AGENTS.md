# AGENTS.md — job-application-automation
Standalone repo. No shared code with ai-software-engineering-assistant. Never import across repos.

## Design (OpenDesign workflow)
- Brand contract: `dashboard/DESIGN.md` + `dashboard/design/tokens.json`. Obey both on every UI change.
- Dashboard template: sidebar → topbar → KPI row → content grid. See DESIGN.md layout section.
- Anti-slop: no gradients/glass/hero-cards on data pages, one accent (emerald #10b981), Inter + mono only.
- All data views: loading / empty / error+retry / success states. Verify 360px + desktop.
- Three.js (`three@0.186.0` exact) on landing hero only, with cleanup + reduced-motion support.

## Engineering
- Backend: FastAPI in `backend/`, routes in `app/routes/`, workers in `app/workers/`. `python3 -c` syntax check after edits.
- Dashboard: Next.js 15 App Router, `app/` routes, client components marked `"use client"`. `tsc --noEmit` must pass.
- Supabase: shared tables (no user_id) vs per-user tables (user_id + RLS). Never add user_id to shared tables.
- Approval gate mandatory — no autonomous-submit path, no skip toggle, ever.
- Tailoring: facts-only from source resume. No fabricated employers/dates/metrics.

## Test hygiene (learned 2026-09-12)
- NEVER `source .env` in a test shell: real SUPABASE_JWT_SECRET kills the
  dev-bypass and real SUPABASE_URL makes supabase() live — mass false failures.
  Tests run with clean env (defaults only). Verify with `env | grep SUPABASE` empty.
