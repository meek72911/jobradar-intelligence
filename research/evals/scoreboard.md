# Scoreboard (updated per lane completion)

| Metric | 2026-09-12 advance pass |
|---|---|
| pytest | 367 passed (359 + 8 browser E2E), 1 skipped (live-RLS needs keys) |
| Coverage | 85% (gate 85 in CI) |
| Lint/format | ruff clean, format clean (py39-pinned) |
| Submit success (real Chromium, 4 adapters) | 4/4 PASS vs local fixtures |
| Silent failures | status blocks on all pollers; unsafe pages abort, never commit partial |
| Fabrication count | 0 (fabcheck enforced in tailor route + pretailor; 422 on violation) |
| Fuzz robustness | garbage-input suite over all parsers/normalizers; 2 real bugs found+fixed |
| Invites per 100 apps | endpoint live (`/metrics/interviews/{user_id}`), awaiting real data |
| Cost per verified submit | $0 infra + OpenRouter per-use |
| Dashboard | tsc clean, oxlint 0 errors, build 22/22, 18 routes all 200 |
