-- Each opt-in belongs to the signed-in user. Only the application backend
-- can manage schedules or read the most recent run.
create table if not exists public.job_scan_subscriptions (
  user_id uuid primary key references auth.users(id) on delete cascade,
  next_scan_at timestamptz not null,
  last_scan jsonb
);

create index if not exists job_scan_subscriptions_due_idx
  on public.job_scan_subscriptions (next_scan_at);

alter table public.job_scan_subscriptions enable row level security;
revoke all on public.job_scan_subscriptions from anon, authenticated, public;
grant select, insert, update, delete on public.job_scan_subscriptions to service_role;
