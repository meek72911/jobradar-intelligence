# INTERVIEW PREP (MNC — short, evidence-backed answers)

**Why JobFlow?** Manual applying is a second job; career-page volume buries good
candidates. I automated the repetitive half and kept the judgment half human.
**Vs LinkedIn/Indeed?** Boards are 24–72h stale with 300+ queued applicants; we
poll ATS APIs + career pages directly and target low-competition slates.
**Why low-competition?** Recruiter review windows (~first 100 apps) make early +
uncrowded strictly better than late + famous. Competition score: freshness + team
size + funding recency, backtest hook included.
**Why mandatory approval?** Liability + quality: volume tools show <2% callbacks and
scam leakage; our gate is server-enforced (403), not a toggle. Auto-send is kill-listed.
**Facts-only tailoring?** LLM reframes source-resume facts per JD; token-overlap
checker blocks anything unverifiable (422, never stored, tested).
**Hallucination prevention?** fabcheck gate + shape validation + zero-tolerance
metric; one failure voids the validation sprint.
**RLS?** Per-user tables carry user_id + `auth.uid()=user_id` policies; shared
tables carry none. Static audit tests + live two-JWT adversarial script.
**Why FastAPI?** Typed Python API, fastest route to tested endpoints; TS reserved
for edges (extension/MCP) that demand it.
**Why pgvector?** Similarity + filters in one query, no second vector service.
**Why Redis?** BullMQ queues with per-domain throttle + jitter for polite polling.
**Why Playwright?** Real submits need real browsers (GH submit needs employer keys
— no public shortcut exists); cached selectors + replay path cut repeat cost.
**ATS differences?** One adapter per ATS, shared form-map cache per company,
harvested schemas (`?questions=true`) without browsers; status blocks per run.
**Retries?** Max 2, exponential backoff, partial form-state resume (tested).
**Duplicates?** `(company_id, ats_job_id)` + `(user_id, posting_id)` upsert keys.
**Success metric?** Invites per 100 applications — endpoint live, sprint will fill it.
**50-app result?** Protocol frozen with pre-set bars; evidence in research/evals/.
Honest answer until run: not yet executed — that's the next milestone.
