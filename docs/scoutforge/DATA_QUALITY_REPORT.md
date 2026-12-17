# ScoutForge X - Data Quality Report (job trust states)

Date: 2026-12-02. Data: real polite crawl of the YC company dataset (`real_full.db`, 355 raw jobs),
filtered to 217 candidates, then a live verification pass fetching each job's own apply URL
(robots-aware, SSRF-safe, 1 req/s per host, `scoutforge/verify.py`). All numbers below are from
real company websites; no synthetic data.

## Trust states

`candidate` (heuristic link only) -> `structured_observed` (JSON-LD on company domain) ->
`active_verified` (job's OWN detail page fetched, open signal, no closed signal) | `closed` |
`stale` | `rejected`. JSON-LD alone can never reach `active_verified`. Every transition writes a
`job_trust_events` row with a human-readable reason and source URL.

## Live verification results (217 candidate jobs)

- 83 active_verified (detail page live, apply CTA present)
- 2 closed (apply URL returned 404)
- 37 structured_observed, 110 candidate (page live but no open/closed signal, or unreachable)
- 5 fetch failures (network/4xx), held back

## Hand review (113 of 217 reviewed = 52%)

All 83 active_verified reviewed by hand against the fetched page text, plus a random sample
(seed 7) of 30 held-back jobs.

**active_verified precision: 81 TP / 1 FP / 1 uncertain = 98.8% (Wilson 95% CI 93.4%-99.8%)**
- FP: one standout.work URL (aggregator board, not a company site). `standout.work` added to JOB_BOARDS.
- Uncertain: one Pelica role whose title was past the 2000-char stored excerpt.
- Caveat: 5 of the 81 TPs rely on board-hosted evidence (ycombinator.com/companies/... pages the
  companies link to). Excluding them: 76/77 = 98.7% (CI 93.0%-99.8%).
- Target was >=95% point precision: MET (98.8%), and the CI lower bound is 93.4%.

**Held-back sample (30): no wrongful promotions found.**
- ~11 real vacancies conservatively held back (10 Wave pages whose apply CTA is not in static
  HTML, Ashby/Zoho JS shells) - costs recall, not precision. Browser fallback (Phase 5) is the fix.
- ~10 marketing persona pages (`/roles/<persona>` on alaan, greatquestion, growthbook, jarmin,
  soharhealth, mezmo) correctly never promoted; these were a systematic FP source in the old
  heuristic path and are now quarantined as `candidate` forever (no open signal on the page).
- 3 standout.work board pages held; 1 fetch failure held.

## Review-driven code fixes (committed)

1. Standalone capital-A "Apply" button counts as an open signal (case-sensitive token, so prose
   "we apply ML" does not match). Before the fix, 60 verified; after, 83.
2. Only a job's OWN detail page can promote/demote it; a careers LISTING page with apply buttons
   is not per-role proof (15 listing-URL jobs verified separately by title-in-page check instead).
3. itertext extraction preserves element boundaries ("fast</p><button>Apply" no longer glues).
4. standout.work classified as a board.

## Recall (separate, on the known synthetic fixture web - LABELED SYNTHETIC)

Ground truth is `fixtures.jobs_of(n)`. Current engine on 60 fixture domains, budget 4 pages:
priority scheduler finds 122 jobs vs FIFO 74 (same data, fewer requests: 225 vs 261).
Fixture recall vs the older baseline remains ~0.87 (fixture set; real-web recall is unknown by
construction - there is no ground truth for the open web).

## Known limitations

- Wave/Ashby/Zoho pages with JS-only apply CTAs stay `candidate` until the browser fallback lands.
- 2000-char version excerpts limit offline re-classification; the live pass uses full page text.
- 21 of 83 active_verified are one employer (Boom Supersonic); review coverage is broad but
  company-concentrated.
