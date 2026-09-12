-- 009_graph_foundation.sql — workflow/graph foundation: runs, traces, events, claims, policy, tools.
-- Idempotency: receipts.application_id unique; invites locked down (RLS, deny-by-default except service_role).

create table if not exists workflow_runs (
  id uuid primary key default gen_random_uuid(),
  graph text not null,
  version text not null,
  user_id uuid not null references auth.users(id) on delete cascade,
  ref_type text not null,
  ref_id text not null,
  status text not null default 'queued',
  node text,
  state_json jsonb not null default '{}',
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

create table if not exists node_traces (
  id uuid primary key default gen_random_uuid(),
  run_id uuid not null references workflow_runs(id) on delete cascade,
  node text not null,
  status text not null,
  started_at timestamptz,
  ended_at timestamptz,
  attempt int not null default 0,
  error text,
  model text,
  tokens int,
  detail_json jsonb not null default '{}'
);

create table if not exists application_events (
  id uuid primary key default gen_random_uuid(),
  run_id uuid references workflow_runs(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  event_type text not null,
  ref_id text,
  detail_json jsonb not null default '{}',
  created_at timestamptz default now()
);

create table if not exists candidate_claims (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  claim text not null,
  claim_type text not null default 'skill',
  confidence float not null default 0.5,
  status text not null default 'unverified' check (status in ('unverified','verified','supported','inferred')),
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

create table if not exists claim_evidence (
  id uuid primary key default gen_random_uuid(),
  claim_id uuid not null references candidate_claims(id) on delete cascade,
  source text not null,
  source_ref text not null default '',
  quote text not null default '',
  created_at timestamptz default now()
);

create table if not exists policy_decisions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  action text not null,
  decision text not null check (decision in ('ALLOW','DENY','HUMAN')),
  reason text not null default '',
  graph text not null default '',
  node text not null default '',
  created_at timestamptz default now()
);

create table if not exists tool_calls (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  run_id uuid references workflow_runs(id) on delete cascade,
  agent text not null,
  tool text not null,
  workflow text not null default '',
  decision text not null default '',
  created_at timestamptz default now()
);

alter table receipts add constraint unique_application_id unique(application_id);

alter table invites enable row level security;
-- invites: RLS enabled with no policies = deny-by-default except service_role.
