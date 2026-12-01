# Known limits, setup, costs
Limits (measured, not hypothetical):
- Live smoke on 6 registry companies: team pages parsed for Druva (17 people), Mindtickle (9), Zscaler (19); 0 for PubMatic, CRED, Meesho (JS-rendered, blocked or timed out). Found people are mostly executives. Recruiter coverage on real sites is low.
- 0 business emails found on those real sites. The app shows NO PUBLIC BUSINESS EMAIL FOUND. That is the honest result, not a failure.
- Benchmark is synthetic and written by the same team as the code: it proves guard-rails and regressions, not real-world accuracy. A real accuracy number needs a manually reviewed set of real pages (not yet built).
- "Startup" is not verified; registry is 6 hand-picked companies with public ATS boards. Registry growth is manual (POST /people/companies).
- Query parser is rule-based; unusual phrasing falls back to a jobs search.
- Not built: Workday/other ATS in this module, pagination beyond `limit`, per-user rate limit on /people/refresh, Supabase migration (SQLite only), Flutter client (none exists in available code), tablet/desktop screenshots, real-phone test.
Setup: `cd backend && python -m venv .venv && pip install -r requirements.txt pytest && PEOPLE_DB=.data/people.db uvicorn app.main:app` ; dashboard `npm ci && npm run dev`, open /people. Tests: `pytest tests/people`; benchmark: `python -m benchmarks.people_benchmark`.
Costs: $0 now. Hosting: SQLite on the existing backend host; at scale move tables to the existing Postgres.
