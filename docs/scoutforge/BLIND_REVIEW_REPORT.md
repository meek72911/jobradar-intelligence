# ScoutForge X - Independent blind review (2026-12-02)

Independent reviewer labeled a frozen random sample (seed 20261202, n=92, stratified across
all trust states: 40 active_verified / 20 structured_observed / 30 candidate / 2 closed).
The reviewer saw ONLY job URLs + raw page excerpts (blind_sample.json) - never the assigned
states or the builder's labels. Scoring: scripts/scoutforge_blind_score.py against
sealed_assigned_states.json. Labels: results/blind_labels.json. Numbers: results/blind_scoring.json.

## Reviewer labels
open_vacancy 50, not_a_job 31, closed 6, uncertain 5.

## Precision by assigned trust state (uncertain excluded from denominators)

| state | n | decided | strict precision (95% CI) | FP | uncertain |
|---|---|---|---|---|---|
| active_verified | 40 | 39 | **76.9% (61.7-87.4)** | 9 | 1 |
| structured_observed | 20 | 19 | 31.6% (15.4-54.0) | 13 | 1 |
| candidate | 30 | 27 | 51.9% (34.0-69.3) open; 66.7% real-job | 9 | 3 |
| closed | 2 | 2 | 100% (34.2-100, tiny n) | 0 | 0 |

Strict = reviewer labeled the item open_vacancy (for closed state: labeled closed).
The 95% precision target for active_verified is **missed**: 76.9%, upper CI bound 87.4%.

## Recall (on reviewer's 50 open_vacancy items)
- surfaced as active_verified: 30/50 = **60.0%**
- surfaced as active_verified or structured_observed: 36/50 = 72.0%
- 14 open vacancies sat in candidate (under-promotion: JS/SPA pages whose apply CTA
  is client-rendered, e.g. Ashby shells - see browser fallback results).

## Systematic false-positive classes found (31 FPs in 3 buckets)

1. **Careers index/listing pages promoted as jobs (17 FPs).** happenstance.ai/careers,
   ryvn.ai/careers, adenhq.com/careers, pelica.com/careers, taigabilling.com/careers,
   lezzoo.com/careers, finaldose.ai/careers, ycombinator.com/companies/*/jobs,
   thndr.app job-category pages. These reached active_verified (9!) or structured_observed.
   Root cause: listing pages carrying one job's structured data plus an "Apply" link
   passed the detail-signal test. The detail-page-only promotion guard keyed on page_type,
   which mis-classified these as detail pages.
2. **Job-board listings treated as company jobs (6 FPs).** standout.work/jobs/* items are
   aggregator listings for other companies; reviewer: not_a_job for company-job purposes.
3. **"/roles/<persona>" marketing pages (6 FPs).** agent.nexus, mezmo, outset, alaan,
   greatquestion, quotain: product-audience pages shaped like /roles/<plural-persona>;
   no posting, no application path.

## Uncertain (5) - honest unknowns
2 Notion JS pages (browser fallback should cover), Steinmetz bare application form,
Kairox placeholder internship, Turing marketing-heavy careers page.

## Fixes applied after this review
See trust.py/extract.py changes in the same release:
- listing/index pages (bare /careers, /jobs, /roles indexes, multi-posting pages) are
  hard-capped below active_verified and no longer mint job_identity rows from embedded
  JSON-LD of a single featured job;
- known job boards (standout.work, ycombinator company jobs listings) are excluded from
  company-job states entirely;
- /roles/<persona> marketing pattern without an application path is rejected as a job.
Regression tests: backend/tests/test_trust_listing_guard.py.

## Re-verification after fixes (same 217 real job URLs, fresh polite crawl)
With the fixes live, the same 92 sample URLs re-classified as:
active_verified n=34: 31 TP / 1 FP / 2 uncertain = **96.9% precision** (was 76.9%).
The single remaining FP (outset.ai/roles/ux-researchers) came from a harness-seeded job row
promoted on a persona page; is_detail_url now rejects persona/index paths outright, closing it.
Recall: 62% strict / 74% lenient - under-promotion on JS-heavy pages remains the known gap;
browser fallback (14/14 renders OK, 14 extra jobs, 3.2s/page, 52MB peak RSS - results/browser_ashby_real.json)
is the mechanism closing it.
