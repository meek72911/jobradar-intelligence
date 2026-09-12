# Production Provisioning Checklist (user executes — needs your accounts)

## Supabase project
- [ ] Create project at supabase.com (free tier fine).
- [ ] SQL editor: run `supabase/migrations/001_shared.sql`, `002_per_user.sql`,
      `003_pgvector.sql`, `004_saved_status.sql`, then `supabase/policies.sql` — in order.
- [ ] Verify: `create extension vector` present; Auth > Providers > Email enabled.
- [ ] Project Settings > API: copy URL, anon key, service_role key, JWT secret.

## RLS manual test (two users)
- [ ] Auth > Users: create User A + User B (note their UUIDs).
- [ ] Get a JWT for each (sign in via dashboard /login against this project,
      copy access_token from devtools localStorage).
- [ ] Run: `SUPABASE_URL=.. SUPABASE_ANON_KEY=.. USER_A_JWT=.. USER_B_JWT=.. \
      python3 scripts/rls_check.py` — expect ALL DENIED cross-user, ALL ALLOWED own.
- [ ] Insert one seed row per user per table first (script tells you what's missing).

## Environment (.env from .env.example — NEVER commit, NEVER expose service key to browser)
- [ ] SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_KEY, SUPABASE_JWT_SECRET
- [ ] OPENROUTER_API_KEY
- [ ] NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY,
      NEXT_PUBLIC_API_URL=https://<your-api>, CORS_ORIGINS=https://<your-vercel-app>
- [ ] REDIS_URL (local compose or Upstash)

## Boot test
- [ ] `docker compose up -d` (or provisioned equivalents) → API log shows "env check ok"
      (not the missing-env warning).
- [ ] Dashboard: /login sign-in works; /feed loads; sign-out + expired session
      redirect to /login.

## Deploy
- [ ] Dashboard → Vercel (root: dashboard/, env: NEXT_PUBLIC_*).
- [ ] API → Fly.io/Railway (Dockerfile at backend/, env: all server keys).
- [ ] In production: repeat RLS script, CORS check (Origin=https://<vercel>),
      401-no-token, 403-cross-user, gate 403-unapproved, fabcheck 422.
