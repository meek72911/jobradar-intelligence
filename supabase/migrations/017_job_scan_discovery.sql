create table if not exists public.job_scan_employer_leads (
  domain text primary key,
  company_name text not null,
  website text not null,
  source_url text not null,
  priority integer not null default 0,
  checked_at timestamptz,
  careers_url text
);

create table if not exists public.job_scan_history (
  user_id uuid not null references auth.users(id) on delete cascade,
  started_at timestamptz not null,
  report jsonb not null,
  primary key (user_id, started_at)
);

alter table public.job_scan_employer_leads enable row level security;
alter table public.job_scan_history enable row level security;
revoke all on public.job_scan_employer_leads, public.job_scan_history from anon, authenticated, public;
grant select, insert, update, delete on public.job_scan_employer_leads, public.job_scan_history to service_role;
