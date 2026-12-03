# Continuous discovery: Pune first

There are three different numbers: startup signals seen, job postings verified
open, and jobs that actually fit an eligible profile. They must never be added
together or presented as interchangeable. A funding event does not prove
hiring; an open job does not prove India eligibility or role fit.

## First startup-signal source (manual staging run)

Venture Center's [seed fund announcements](https://seedfund.venturecenter.co.in/announcements/)
are published through the documented [WordPress Pages API](https://developer.wordpress.org/rest-api/reference/pages/).
The source fetcher requests one fixed endpoint, limits response size, and does
not follow redirects or item links. It retains short attributed dated leads,
not copies of articles. The source can mention a company outside Pune or report
an award rather than funding. Every lead remains unverified and never becomes
a posting or referral on the strength of the announcement.

Run from `backend`:

```sh
python -m app.workers.refresh_company_signals
python -m app.workers.refresh_company_signals --apply \
  --expect-supabase-url "$SUPABASE_URL"
```

The first command reads the public source only. Apply requires a dedicated
staging service key and explicit matching project URL. The worker polls at
most once daily during serial use, remembers only successful snapshots as its
conditional fetch cursor, and inserts new evidence idempotently. A source error
or unchanged feed must not erase evidence or expire a job. This command does
not install a schedule. Until a verified scheduler is the sole writer, do not
run the apply command concurrently.

## Where to expand

- The [Venture Center startup directory](https://www.venturecenter.co.in/startups-and-success-stories/startups)
  is a promising companion for resolving company names to domains. A Dec 3
  inspection found 142 company cards and 117 distinct external HTTPS
  hostnames. On the five newest raw announcement items, employer-site checks
  confirmed three Pune locations and two outside Pune. Three had official
  careers pages. The
  directory and feed do not share entity IDs; keep ambiguous joins in review.
  No documented public structured endpoint or permission for recurring HTML
  collection was verified, so the directory is not enabled as a crawler.
- Approve a small number of first-party local incubator, investor, and employer
  sources before expanding to the rest of India, then global. Source location
  is not company location. Require evidence of company identity, the actual
  event date/type and city/country. A company with no verified employer-owned
  careers page remains watch-only. A public professional profile can be a
  referral lead only if current and relevant; never auto-contact anyone.
- Collect jobs only from public job content published on the employer's
  verified domain. Do not fetch ATS APIs, ATS-hosted boards or embeds,
  aggregators, or redirects to any of these. Require a directly verifiable
  open role, company-owned job evidence and clear geographic eligibility.
  Respect site access rules. Reconcile closures only from reliably complete
  results, not a blocked, partial or unexpectedly empty page. Remote alone
  does not mean India-eligible.
- Keep web hosting separate from the refresh loop. [Render cron](https://render.com/docs/cronjobs)
  has a monthly minimum and is out at a strict zero budget. Use GitHub Actions
  for CI, not as a production crawler, per its [usage terms](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#actions).
  Test bounded [Supabase Cron](https://supabase.com/docs/guides/cron) jobs on
  the dedicated staging database, with a single job lease, soft request
  limits, no secret in source or logs, and a kill switch. No browser interaction
  or paid model belongs in the polling path.
- No recurring job collector is enabled by this runbook. The reworked
  `app.workers.refresh` module calls the employer-direct collector and matches
  one explicit profile. Its first adapter reads TMLC's current role cards and
  same-host details. It does not follow any apply action, save the source's
  prose, or expire jobs from a failed or missing page.
  Leave historical board data intact but exclude it from the direct-careers
  feed. If testing a future scheduler,
  never pass reusable credentials through pg_net: [queued request details are observable](https://supabase.com/kb/troubleshooting/database-roles-can-read-request-headers-queued-by-pg_net-ad6357).
  Record actual worker outcomes, not just scheduled enqueues.

## Prove that it improves

The Dec 3, 2026 historical matcher replay used 39 sampled listings, including
36 legacy ATS listings. It does not measure employer-owned careers coverage.
The Pune early-career rule pass returned four before and after the change:
the 10+ year Blitzy role dropped out and the 0–3 year TMLC GenAI opening entered.
A sales-first internship still ranked too high. This shows a specific ranking
improvement, not 4 confirmed profile matches or a representative recall rate.
The [offline fit replay](pune-fit-replay.md) retains seven attributed test cases
for investigating leakage without using real profile details or network calls.

For each source and geography record request/time cost, new unique evidence,
verified new employers, distinct open postings, eligible roles, high-fit
roles, duplicate rate, and error/staleness rate. Spot-check published matches
for precision and independent first-party careers pages for missed jobs. Use a
fixed held-out sample, including a genuine early-career match, a misleading
sales title, an experienced-only role, and a non-India-eligible remote role.

Start with rule changes that improve that sample and do not worsen the hard
eligibility gates. Review labeled reasons for skips/saves rather than treating
clicks as ground truth. After enough measured runs, devote more of a fixed
crawl budget to sources that reliably yield unique eligible jobs and reserve
some of the budget for newer sources. Don't let the crawler invent sources,
alter access rules, or silently lower the match bar to fill a quota.
