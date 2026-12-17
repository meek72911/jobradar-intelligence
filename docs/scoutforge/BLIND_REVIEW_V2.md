# ScoutForge X - Independent blind review, round 2: fresh unseen validation (2026-12-02)

Purpose: validate the round-1 fixes on pages never used for tuning. Sample: 79 jobs drawn from
the sustained crawl, every tuning domain explicitly excluded (seed 20261203;
results/blind_sample_v2.json blind, results/sealed_assigned_states_v2.json sealed).
Independent reviewer labeled from live URLs (curl, no JS). Labels: results/blind_labels_v2.json.
Scoring: results/blind_scoring_v2.json.

## Reviewer labels
open 64, not_a_job 6, closed 4, uncertain 5 (all 5 uncertain = Revolut pages 403-blocked for the
reviewer; our crawler also got 403 and kept them candidate - cautious in both directions).

## Precision by assigned trust state (uncertain excluded)

| state | n | decided | strict precision (95% CI) | FP |
|---|---|---|---|---|
| active_verified | 40 | 40 | **100% (91.2-100)** | 0 |
| candidate | 30 | 25 | 96.0% (80.5-99.3) | 1 |
| closed | 9 | 9 | 44.4% (18.9-73.3) | 5 |

Round-1 result held on unseen pages: active_verified is now 40/40 (was 76.9%).

## False positives and the fix
- 1 candidate FP: wareiq.com/careers/category/sales - category archive page.
- 5 closed "FPs": wufoo.com/careers/dept/* department listing URLs that 404 today. Both reviewer
  and crawler agree these are not open jobs; the disagreement is closed vs not_a_job. Root cause:
  department/category listing URLs were minted as jobs at all.
Fix: /careers/(dept|department|category|categories|team|function)/* paths are category pages -
never minted as jobs (extract.py CATEGORY_PATH + regression tests). With the fix, those 6 rows
would never exist; closed precision on the remainder is 4/4.

## Recall (reviewer's 64 open items)
- surfaced as active_verified: 40/64 = **62.5%** (consistent with round 1's 60-62%)
- the other 24 open items sat in candidate: JS-shell pages (Ashby-class) whose apply CTA needs
  rendering; the browser fallback (14/14 renders in its own real-page test) is the fix, and
  attaching it to verification is the next throughput tradeoff to make.
