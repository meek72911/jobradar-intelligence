# ARCHITECTURE

```
Next.js 15 (Vercel) ──HTTPS/JWT──▶ FastAPI (Fly/Railway, Docker)
        │                                │
        │ Supabase Auth (session)        ├─▶ Supabase Postgres + pgvector + RLS
        │                                ├─▶ Redis (BullMQ queues: sourcing, discovery×4, submit)
        │                                └─▶ Playwright workers ─▶ Steel (CDP) ─▶ ATS ×4
                                                │                        │ GH/Lever/Ashby/WD
                                                └─ form maps ◀── harvesters (no browser)
```

## Data split (the core decision)
- SHARED/global (no user_id): companies, postings, seen_postings, company_form_maps.
  One crawl benefits every present and future user.
- PER-USER (user_id + RLS `auth.uid()=user_id`): profiles, resumes, matches,
  applications, receipts, credentials, status updates, referrals, invites.

## Request flow (submit path)
Job → Match → Tailor → fabcheck(422) → Review → Approve → Submit → Receipt → Track
- Every user boundary re-checked server-side (401 no token / 403 cross-user /
  403 unapproved / 422 fabricated). The UI gate is UX; the API gate is the lock.
- Adapters: cached selectors → full Playwright → attempt logs → receipt.
  Replay layer parked until 10 recorded submits.

## Key files
`backend/app/{routes,workers,adapters,lib,core}` · `dashboard/{app,components,lib}` ·
`supabase/migrations/001-004` + `policies.sql` · `queues/definitions.ts`
