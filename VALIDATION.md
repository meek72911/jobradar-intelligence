# VALIDATION (evidence index — no cherry-picking)

## Fixture E2E (real Chromium, local forms)
`backend/scripts/ats_validation.py` → `research/evals/ats_validation.md`
4/4 PASS: greenhouse 4.3s · lever/ashby ~4s · workday ~70s (wizard sleeps).
Each record: success, latency, attempts, confirmation seen, receipt-shaped output.

## Live discovery (production ATS endpoints, read-only)
`backend/scripts/live_board_check.py` → `research/evals/ats_live_boards.md`
2026-09-12: greenhouse 17 jobs (0.9s) · leverdemo 13 (2.6s) · ashby 71 (1.1s) ·
nvidia Workday 40 stubs sampled (3.5s).

## Test suite
122 pytest (114 unit/contract/journey + 8 browser E2E), 89%→85% coverage (gate 85),
ruff clean (py39-pinned), tsc + oxlint clean, 10/10 build, MiniDB journey contracts,
garbage-fuzz over all parsers (2 real bugs found and fixed).

## 50-application sprint (pending real-world run)
Protocol frozen: `research/evals/validation_50.md`. Evidence templates:
`sprint_evidence.csv` (per-app rows) + `sprint_summary.md` (computed metrics).
Success bars locked BEFORE the sprint: submission ≥90%, silent failures = 0,
fabrications = 0, beat the ~2% volume-tool callback baseline on invites/100.
