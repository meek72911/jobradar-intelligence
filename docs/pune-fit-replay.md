# Pune role-fit replay: an offline spot check

Run from the repository root with the backend virtualenv installed:

```sh
backend/.venv/bin/python scripts/replay_pune_fit.py
```

This calls the real scoring function at a fixed timestamp using seven frozen,
paraphrased entries in
[`backend/tests/fixtures/pune_profile_replay.json`](../backend/tests/fixtures/pune_profile_replay.json).
No network, account, or database calls. The fixture includes employer-controlled
source URLs observed on 2026-12-03, not a guarantee that vacancies are still open.
It is an artificial profile: entry-level, Pune first, India and eligible remote
allowed, targeting AI solutions, forward deployment, GenAI automation and AI
business analysis. No personal profile or job-description copies are included.

Labels use stated duties and hard conditions, not the match score. A **positive**
has relevant hands-on work and explicit early-career access. A **negative** is
incompatible on material requirements or primarily outside the target work.
**Conditional** is neither counted as a positive nor a negative: the posting
depends on experience, practical location, or deliberate expansion of scope.
A positive is worth reviewing, not evidence any specific applicant qualifies.

Current outcome: both positives surface, one of two hard negatives surfaces,
and two of three conditional roles surface. Prepreater still ranks among the
top because the job title and local geography fit despite sales-first duties.
Blitzy is correctly filtered by its required experience. Kyvo is not an
explicit title target; adding generic AI Engineer labels by default is not
justified. Output ties are sorted by fixture ID for readability, not as a
claim about production tie-breaking.

This is a diagnostic set assembled after reviewing known failures, not a blind
holdout. The wider 39-posting board pull was exploratory; it had no independent
labels for every posting and is not the bundled frozen corpus. Do not report
precision/recall for those 39 or treat the seven-case tallies as a performance
estimate. Inclusion uses the scorer output, not a feed threshold sweep.

## When to change ranking

- The observed source conditions justified testing two local defects: the
  relevant early-career GenAI alias and the mandatory long experience phrase.
  They did not justify an automatic score-threshold change.
- Even on this set, a higher numeric cutoff would not solve the sales-first
  error: it shares a score with true local positives. Test duties-based
  separation first, holding verification, work authorization, geography and
  eligibility gates fixed; a separate reviewer should label clear technical
  sales-engineering positives as counterexamples.
- Before promotion, freeze a separate blinded holdout with per-role/per-region
  judgments and a reproducible set of candidate results. Compare precision at
  the review depth, eligible-positive recall, and hard-negative leakage
  against the existing matcher. Require no verified eligibility regressions
  and check improvements by slice instead of only aggregate volume. Flag
  results for human review, never auto-tune on this fixture.
- A click/open or application is behavioral feedback, not a fit label; no
  action is not a negative. Explicit reviewed reasons can nominate cases
  for subsequent independent labeling. Keep scores and labels separate.
