# Adapters — canonical implementation lives in `backend/app/adapters/` (Python Playwright).

The `*.ts` stubs in this folder are legacy placeholders from the Phase 1 scaffold.
Canonical, tested code: `backend/app/adapters/{base,greenhouse,lever,ashby,workday}.py`
(tested in `backend/tests/test_adapters.py` + `test_phase3.py` against fake pages —
no browser needed for unit tests; `playwright install` + real runs required for E2E).
