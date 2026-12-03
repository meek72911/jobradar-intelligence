# Greenhouse catalog refresh preflight

This is a count-only probe, **not a deployed function or a scheduled refresh**. It performs
no database writes and includes no Supabase credentials. It never returns job descriptions,
apply links or upstream error bodies.

From the repository root: `node --test supabase/functions/catalog_refresh/collector.test.mjs`
(Node 22+; network-free fixtures). The Edge adapter uses web APIs shared by Node and Deno.
A manually provisioned preflight must use POST, be explicitly enabled with
`JOBRADAR_CATALOG_ENABLED=1`, and have a 64-character lowercase hexadecimal
`JOBRADAR_CATALOG_TOKEN` managed through a secret store. Supply it only over HTTPS as an
Authorization Bearer from a trusted caller, never via `pg_net` or a logged request/tool.
Leave it disabled by default. No deployment, cron, lease or reconciliation is configured here.

Only the two ownership-reviewed Greenhouse boards are fetched, serially and without
redirects. The collector requires HTTP 200, bounded decoded content, a matching provider
count, valid unique job IDs, and allowed apply hosts. Empty or partial boards need review;
the preflight cannot expire jobs. Ownership checks expire 30 days after their recorded date.
