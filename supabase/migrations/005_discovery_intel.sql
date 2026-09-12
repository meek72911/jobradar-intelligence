-- 005_discovery_intel.sql — master-plan database evolution (§48).
-- Shared/global first (no user_id), per-user last (user_id + RLS).

-- Source registry: WHERE/HOW/WHEN to look (§6).
create table if not exists source_registry (
  id uuid primary key default gen_random_uuid(),
  company_id uuid references companies(id) on delete cascade,
  source_url text not null unique,
  source_type text not null default 'ats',
  ats_type text not null default 'unknown',
  board_id text,
  crawl_interval_s int not null default 900,
  last_checked timestamptz,
  last_success timestamptz,
  last_failure timestamptz,
  consecutive_failures int not null default 0,
  source_health text not null default 'HEALTHY' check (source_health in ('HEALTHY','DEGRADED','PAUSED')),
  source_confidence float not null default 0.5,
  cache_ttl_s int not null default 3600,
  robots_status text,
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

create table if not exists company_sources (
  company_id uuid references companies(id) on delete cascade,
  source_url text not null,
  source_type text not null default 'careers',
  primary key (company_id, source_url)
);

-- Canonical jobs: one posting, many sources (§12).
create table if not exists posting_sources (
  posting_id uuid references postings(id) on delete cascade,
  source_url text not null,
  is_primary boolean not null default false,
  dup_confidence float not null default 1.0,
  primary key (posting_id, source_url)
);

create table if not exists recruiting_entities (
  id uuid primary key default gen_random_uuid(),
  name text not null unique,
  entity_type text not null default 'employer' check (entity_type in ('employer','agency','unknown'))
);

-- Discovery runs + events: explainable pipeline (§49).
create table if not exists discovery_runs (
  id uuid primary key default gen_random_uuid(),
  started_at timestamptz default now(),
  finished_at timestamptz,
  stats_json jsonb not null default '{}'
);

create table if not exists discovery_events (
  id uuid primary key default gen_random_uuid(),
  run_id uuid references discovery_runs(id) on delete cascade,
  event_type text not null,
  ref_id text,
  detail_json jsonb not null default '{}',
  created_at timestamptz default now()
);

-- Job versioning: content hashes catch salary/location/requirement edits (§15).
create table if not exists posting_versions (
  id uuid primary key default gen_random_uuid(),
  posting_id uuid references postings(id) on delete cascade,
  content_hash text not null,
  jd_text text,
  seen_at timestamptz default now()
);
create index if not exists posting_versions_posting_idx on posting_versions(posting_id);

-- Source health rollups (§50).
create table if not exists source_health (
  source_url text primary key,
  checked_at timestamptz default now(),
  ok_2xx int not null default 0,
  rate_429 int not null default 0,
  err_5xx int not null default 0,
  timeouts int not null default 0,
  parser_failures int not null default 0,
  avg_latency_ms int not null default 0,
  status text not null default 'HEALTHY' check (status in ('HEALTHY','DEGRADED','PAUSED'))
);

-- Per-domain crawl policies: robots + politeness (§8-9).
create table if not exists source_policies (
  domain text primary key,
  robots_txt text,
  crawl_delay_s float not null default 2.0,
  max_concurrency int not null default 1,
  notes text,
  updated_at timestamptz default now()
);

-- Hiring momentum per company (§20).
create table if not exists hiring_signals (
  company_id uuid primary key references companies(id) on delete cascade,
  active_jobs int not null default 0,
  added_24h int not null default 0,
  added_7d int not null default 0,
  eng_openings int not null default 0,
  computed_at timestamptz default now()
);

-- PER-USER tables below (user_id + RLS).

create table if not exists company_watchlists (
  user_id uuid not null references auth.users(id) on delete cascade,
  company_id uuid not null references companies(id) on delete cascade,
  created_at timestamptz default now(),
  primary key (user_id, company_id)
);

create table if not exists council_sessions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  posting_id uuid references postings(id) on delete cascade,
  complexity int not null default 5,
  mode text not null default 'fast' check (mode in ('rules','fast','full')),
  created_at timestamptz default now()
);

create table if not exists council_votes (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references council_sessions(id) on delete cascade,
  advisor text not null,
  decision text not null check (decision in ('APPLY','REVIEW','WATCH','SKIP')),
  confidence float not null default 0.5,
  reasoning text not null default ''
);

create table if not exists council_reviews (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references council_sessions(id) on delete cascade,
  reviewer text not null,
  target_advisor text not null,
  scores_json jsonb not null default '{}'
);

create table if not exists council_verdicts (
  session_id uuid primary key references council_sessions(id) on delete cascade,
  agreement text not null default '',
  clashes text not null default '',
  blind_spots text not null default '',
  recommendation text not null check (recommendation in ('APPLY','REVIEW','WATCH','SKIP')),
  confidence float not null default 0.5,
  first_step text not null default '',
  dissent_json jsonb not null default '[]'
);

create table if not exists evidence_records (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  claim text not null,
  evidence_json jsonb not null default '{}',
  confidence float not null default 0.5,
  created_at timestamptz default now()
);
