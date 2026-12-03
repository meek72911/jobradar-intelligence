# JobRadar single-host staging

This optional package runs the existing authenticated Next.js dashboard and
FastAPI application as a single web service. Next listens on Render's public
`PORT`. FastAPI listens only on loopback, and Next forwards the manual-product
API paths at `/api`. The standard development setup is unchanged.

## Release gates

1. Confirm an authorized **staging** Supabase project and the signed-in project's
   auth issuer. Do not reuse production credentials or pause an unrelated
   project. Supabase Free allows [two active projects](https://supabase.com/docs/guides/platform/billing-on-supabase).
2. Apply the intended migrations and policies to staging. Seed owner-approved,
   verified job inputs and establish a refresh procedure before calling the feed
   ready. Do not use an empty or synthetic database as proof of live coverage.
3. Check [Render's included usage and overages](https://render.com/docs/free#bandwidth-and-build-pipeline).
   A Free compute instance can still incur workspace bandwidth/build charges
   if a payment method exists. For a strict zero-cost release, verify the
   workspace cannot incur those charges (no payment method or an effective
   zero-dollar spend limit). Never upgrade automatically.
4. Verify that email/redirect configuration, login, onboarding, matches, manual
   approval, the external official apply URL, and application tracking work on
   staging. Never submit a real application during smoke testing.

## Render web service configuration

| Setting | Value |
| --- | --- |
| Repository | `https://github.com/meek72911/jobradar-intelligence.git` |
| Branch | Approved staging branch; not `main` |
| Runtime | Docker |
| Compute plan | **Free** |
| Docker build context | Repository root (`.`) |
| Dockerfile | `deploy/Dockerfile` |
| Start override | None; use the Dockerfile command |
| Region | Singapore, if available on the selected Free plan |
| Health check path (dashboard if available) | `/api/health` |
| Auto-deploy | Off for initial verification |

Configure exactly these public and server settings. Use the secure settings
interface; do not send or paste secrets into an ordinary message.

| Key | Value / scope |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | Staging Supabase HTTPS URL, public Docker build argument |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Staging publishable key or legacy JWT anon key, public Docker build argument |
| `SUPABASE_URL` | The same staging URL at runtime |
| `SUPABASE_SERVICE_KEY` | Staging backend secret, runtime only; no Dockerfile build argument |
| `SUPABASE_JWT_SECRET` | Runtime only, and only if the staged project's auth still uses legacy HS256 |

Render's [Docker documentation](https://render.com/docs/docker) explains how
environment variables reach builds. The Dockerfile declares only the two public
arguments and excludes local environment files. The supervisor does not pass
server credentials into Next. The app itself authenticates and authorizes API
calls; the proxy is not an authentication mechanism. Auto-submission is
disabled in this build and its endpoints are excluded from the public proxy.

The bundle intentionally provisions no paid LLM, Redis, persistent disk, or
headless browser. Manual apply and tracking do not require an LLM. Optional
LLM tailoring is disabled in the single-host build and is not made public by
its API proxy. Existing
in-process data outside Supabase, including local crawler/people SQLite data,
does not survive a Render restart: do not put the canonical dataset there.
Do not claim that ongoing discovery and refresh are deployed unless the
durable source, worker schedule and successful runs have been verified.

Render Free is for staging, not production. [After 15 minutes idle the service
can spin down, then takes roughly a minute to wake](https://render.com/docs/free#spinning-down-on-idle).
Open it shortly before a live interview; don't use an artificial keepalive.

## Startup evidence and employer-owned careers pages

The Pune-first watchlist contains dated employer or lead-investor evidence.
It is a starting point for review, not proof that a company is hiring. Startup
discovery may use approved first-party incubator and investor announcements;
job verification must use the employer's own public careers or job-detail page.

For staging validation, record the employer's verified domain, the exact
first-party job URL, publication or verification date, and evidence that the
role is open and eligible for the location. An off-domain ATS link, ATS embed,
job board or redirect to any of these is not eligible as a posting source.
Companies without a verifiable employer-owned page stay on the watchlist.
Historical ATS records are not evidence for the direct-careers feed.

Do not run the legacy `app.workers.startup_intake --apply` board registration.
Use `python -m app.workers.direct_careers` for a read-only check of the first
approved employer. The guarded `app.workers.refresh` command now uses direct
pages only; it needs an onboarded test user and the exact expected project URL.
This hosting package starts the web app and API only. It does not schedule
the collector, discover new employer sites automatically, or infer closures.

## Local package and entry-point checks

Use a disposable staging Supabase account, not production. With the needed
environment variables available only in the local shell:

```sh
docker build -f deploy/Dockerfile \
  --build-arg NEXT_PUBLIC_SUPABASE_URL \
  --build-arg NEXT_PUBLIC_SUPABASE_ANON_KEY \
  -t jobradar-single-host .
docker run --rm --publish 127.0.0.1:10000:10000 \
  --env SUPABASE_URL --env SUPABASE_SERVICE_KEY --env SUPABASE_JWT_SECRET \
  jobradar-single-host
```

Expect a dashboard at the public URL and a successful `GET /api/health`.
The API health check establishes process/proxy availability, not that a
Supabase connection or catalog is populated. Finally verify that an unsigned
feed request gets `401`, API docs and automated submit are not routed, signed-in
operations work against the isolated project, and requests do not expose the
backend's loopback port or service credentials.
