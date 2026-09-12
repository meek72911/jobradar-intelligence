# SECURITY (Phase 9 pass — code-verified; live-DB items need provisioned Supabase)

## Verified in code + tests
- [x] JWT validation: `app/core/auth.py` — Supabase HS256 when secret set, dev-bypass
      otherwise (startup log warns). Tests: valid/forged/missing/garbage tokens.
- [x] Cross-user access: every `{user_id}` route + every id-scoped route checks the
      token user against the row owner. Tests: 403 matrix across feed/tracker/matches/
      metrics/submit/inbox/referral; journey-level intruder test.
- [x] RLS policies: static audit test proves all 8 per-user tables have
      `auth.uid()=user_id` policies; migration-scope test proves shared tables carry
      no `user_id`. Live adversarial script: `backend/scripts/rls_check.py` (run after
      provisioning with two real JWTs).
- [x] Service-key isolation: service key lives server-side (`.env`, never
      `NEXT_PUBLIC_*`); browser uses anon key + session JWT only.
- [x] Unapproved submission → 403 (tested: pending + rejected states).
- [x] Fabricated tailoring → 422 + never stored (test asserts block path).
- [x] CORS: allowlist from `CORS_ORIGINS` (verified preflight); credentials on.
- [x] Input validation: status whitelists, email checks, invite-token single-use
      (second accept → 400, tested); normalizers survive garbage fuzz.
- [x] Rate limiting: per-domain throttle + jitter (timing-tested); max-2 retries
      with backoff (tested); partial form-state resume (tested).

## Open before real users (honest list)
- [ ] Run `scripts/rls_check.py` against provisioned Supabase (User A vs User B).
- [ ] Envelope encryption for `ats_credentials.encrypted_blob` (table exists;
      encrypt-before-store helper not yet written — no real passwords until then).
- [ ] Resume PDF sanitization on upload (strip scripts/metadata before submit).
- [ ] Turn on Supabase leaked-password protection + email confirmations.
