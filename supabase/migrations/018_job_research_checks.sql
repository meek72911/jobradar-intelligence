-- Shared research history contains only public posting URLs and source attribution.
create table if not exists public.job_research_checks (
  url text primary key,
  checked_at timestamptz not null,
  outcome text not null,
  monitoring boolean not null default false,
  hint jsonb not null
);
create index if not exists job_research_verified_due_idx
  on public.job_research_checks (checked_at) where monitoring;
alter table public.job_research_checks enable row level security;
revoke all on public.job_research_checks from public, anon, authenticated;
grant select, insert, update, delete on public.job_research_checks to service_role;
