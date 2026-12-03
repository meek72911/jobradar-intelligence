-- 000_extensions.sql — MUST run first: 001/002 create vector columns.
create extension if not exists vector;
create extension if not exists pgcrypto;
-- 001_shared.sql — GLOBAL tables, NO user_id. One sourcing/discovery run benefits all users.
create table if not exists companies (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  careers_url text,
  ats_type text not null check (ats_type in ('greenhouse','lever','ashby','workday','unknown')),
  ats_board_token text,
  team_size int,
  funding_date date,
  batch text,
  source text,
  competition_score float default null,
  created_at timestamptz default now()
);

create table if not exists postings (
  id uuid primary key default gen_random_uuid(),
  company_id uuid references companies(id) on delete cascade,
  ats_job_id text not null,
  title text not null,
  location text,
  seniority text,
  jd_text text,
  url text,
  posted_at timestamptz,
  first_seen_at timestamptz default now(),
  embedding vector(1536),
  unique(company_id, ats_job_id)
);
create index if not exists postings_company_idx on postings(company_id);

create table if not exists seen_postings (
  posting_id uuid primary key references postings(id) on delete cascade,
  seen_at timestamptz default now()
);

-- Shared form-map cache per company (PRD 7): all users applying to same company reuse it.
create table if not exists company_form_maps (
  company_id uuid primary key references companies(id) on delete cascade,
  ats_type text not null,
  form_schema_json jsonb not null default '{}',
  last_validated_at timestamptz,
  last_successful_run timestamptz
);
-- 002_per_user.sql — every table has user_id. RLS enforces auth.uid() = user_id.
create table if not exists profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  target_roles text[] default '{}',
  locations text[] default '{}',
  seniority text,
  embedding vector(1536),
  created_at timestamptz default now()
);

create table if not exists resumes (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  variant_key text not null check (variant_key in ('base','ai_automation','finance_adjacent')),
  source_text text not null,
  version int not null default 1,
  created_at timestamptz default now(),
  unique(user_id, variant_key, version)
);

create table if not exists matches (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  posting_id uuid not null references postings(id) on delete cascade,
  score float not null default 0,
  reasons_json jsonb default '{}',
  status text default 'pending' check (status in ('pending','approved','rejected','applied')),
  tailored_diff_json jsonb default null,
  created_at timestamptz default now(),
  unique(user_id, posting_id)
);
create index if not exists matches_user_score_idx on matches(user_id, score desc);

create table if not exists applications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  posting_id uuid not null references postings(id) on delete cascade,
  resume_version int not null,
  intended_answers_json jsonb default '{}',
  approval_state text default 'pending' check (approval_state in ('pending','approved','rejected')),
  created_at timestamptz default now()
);

create table if not exists receipts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  application_id uuid not null references applications(id) on delete cascade,
  submitted_at timestamptz default now(),
  method text default 'manual' check (method in ('manual','playwright')),
  fields_json jsonb default '{}',
  attempt_logs_json jsonb default '[]'
);

create table if not exists ats_credentials (
  user_id uuid not null references auth.users(id) on delete cascade,
  ats_type text not null,
  encrypted_blob text not null,
  created_at timestamptz default now(),
  primary key (user_id, ats_type)
);

-- Phase 3+ (created now so no rework later, unused in Phase 1)
create table if not exists status_updates (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  application_id uuid references applications(id) on delete cascade,
  source_email text,
  parsed_status text,
  raw_snippet text,
  created_at timestamptz default now()
);

create table if not exists referral_signals (
  id uuid primary key default gen_random_uuid(),
  posting_id uuid references postings(id) on delete cascade,
  employee_post_url text,
  signal_text text,
  found_at timestamptz default now()
);

create table if not exists referral_drafts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  posting_id uuid references postings(id) on delete cascade,
  draft_text text not null,
  approved boolean default false,
  created_at timestamptz default now()
);

create table if not exists invites (
  email text primary key,
  token text not null,
  status text default 'pending',
  created_by uuid references auth.users(id),
  created_at timestamptz default now()
);
-- 003_pgvector.sql — indexes only (extensions live in 000_extensions.sql).
create index if not exists postings_embedding_idx on postings using ivfflat (embedding vector_cosine_ops) with (lists = 100);
create index if not exists profiles_embedding_idx on profiles using ivfflat (embedding vector_cosine_ops) with (lists = 10);
-- 004_saved_status.sql — adds 'saved' to matches.status for feed Save (plan item 28).
alter table matches drop constraint if exists matches_status_check;
alter table matches add constraint matches_status_check
  check (status in ('pending','saved','approved','rejected','applied'));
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
-- 006_match_decisions.sql — APPLY/REVIEW/WATCH/SKIP triage (§22).
-- matches.status gains 'watch' + 'skipped'; approved/applied still flow via gate/submit.
alter table matches drop constraint if exists matches_status_check;
alter table matches add constraint matches_status_check
  check (status in ('pending','saved','watch','skipped','approved','rejected','applied'));
-- 007_answers_settings.sql — answer library (§26) + automation control center (§60).
-- Approval-required stays ALWAYS ON: no column can disable it by design.
create table if not exists answer_library (
  user_id uuid not null references auth.users(id) on delete cascade,
  question_key text not null,
  answer text not null,
  approved boolean not null default false,
  updated_at timestamptz default now(),
  primary key (user_id, question_key)
);

create table if not exists user_settings (
  user_id uuid primary key references auth.users(id) on delete cascade,
  discovery_on boolean not null default true,
  auto_tailor_on boolean not null default true,
  email_monitoring_on boolean not null default false,
  notifications_on boolean not null default true,
  draft_suggestions_on boolean not null default true,
  updated_at timestamptz default now()
);
-- 008_scale_discovery.sql — ATS registry, posting freshness/versioning columns (§15, §19-20).
create table if not exists ats_registry (
  ats_type text primary key,
  detection_patterns text[] not null default '{}',
  endpoint_pattern text,
  adapter text not null,
  status text not null default 'ACTIVE' check (status in ('ACTIVE','DEGRADED','PAUSED')),
  last_successful_test timestamptz
);

insert into ats_registry (ats_type, detection_patterns, endpoint_pattern, adapter, status) values
  ('greenhouse', array['boards.greenhouse.io','job-boards.greenhouse.io'],
   'GET boards-api.greenhouse.io/v1/boards/{token}/jobs', 'greenhouse', 'ACTIVE'),
  ('lever', array['jobs.lever.co'],
   'GET api.lever.co/v0/postings/{token}?mode=json', 'lever', 'ACTIVE'),
  ('ashby', array['jobs.ashbyhq.com'],
   'GET api.ashbyhq.com/posting-api/job-board/{slug}', 'ashby', 'ACTIVE'),
  ('workday', array['myworkdayjobs.com'],
   'POST {host}/wday/cxs/{tenant}/{site}/jobs', 'workday', 'ACTIVE')
on conflict (ats_type) do nothing;

alter table postings add column if not exists last_seen_at timestamptz;
alter table postings add column if not exists last_verified_at timestamptz;
alter table postings add column if not exists last_changed_at timestamptz;
alter table postings add column if not exists content_hash text;
alter table postings add column if not exists verification text not null default 'UNCERTAIN'
  check (verification in ('VERIFIED','RECENTLY_VERIFIED','STALE','UNCERTAIN','EXPIRED'));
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
-- 010_acquisition.sql — learned source adapters + posting enrichment columns.
-- Adapter configs are DATA (versioned), never hard-coded logic (§10).
create table if not exists source_adapters (
  id uuid primary key default gen_random_uuid(),
  company_id uuid references companies(id) on delete cascade,
  adapter_json jsonb not null default '{}',
  version int not null default 1,
  history jsonb not null default '[]',
  last_validated timestamptz,
  created_at timestamptz default now(),
  updated_at timestamptz default now(),
  unique(company_id)
);

alter table postings add column if not exists canonical_url text;
alter table postings add column if not exists salary_min numeric;
alter table postings add column if not exists salary_max numeric;
alter table postings add column if not exists employment_type text;
alter table postings add column if not exists remote_type text;
alter table postings add column if not exists valid_through timestamptz;
-- policies.sql — run after migrations. Shared tables: read for authenticated, write via service key only.
alter table companies enable row level security;
alter table postings enable row level security;
alter table seen_postings enable row level security;
alter table company_form_maps enable row level security;
alter table profiles enable row level security;
alter table resumes enable row level security;
alter table matches enable row level security;
alter table applications enable row level security;
alter table receipts enable row level security;
alter table ats_credentials enable row level security;
alter table status_updates enable row level security;
alter table referral_signals enable row level security;
alter table referral_drafts enable row level security;

-- Shared: any authenticated user can read (global discovery data)
create policy "shared read" on companies for select to authenticated using (true);
create policy "shared read" on postings for select to authenticated using (true);
create policy "shared read" on seen_postings for select to authenticated using (true);
create policy "shared read" on company_form_maps for select to authenticated using (true);
create policy "shared read" on referral_signals for select to authenticated using (true);

-- Per-user: strict isolation
create policy "own profile" on profiles for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own resumes" on resumes for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own matches" on matches for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own applications" on applications for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own receipts" on receipts for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own creds" on ats_credentials for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own status" on status_updates for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own drafts" on referral_drafts for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- Master-plan tables (§48): shared read, per-user isolation.
alter table source_registry enable row level security;
alter table company_sources enable row level security;
alter table posting_sources enable row level security;
alter table recruiting_entities enable row level security;
alter table discovery_runs enable row level security;
alter table discovery_events enable row level security;
alter table posting_versions enable row level security;
alter table source_health enable row level security;
alter table source_policies enable row level security;
alter table hiring_signals enable row level security;
alter table company_watchlists enable row level security;
alter table council_sessions enable row level security;
alter table council_votes enable row level security;
alter table council_reviews enable row level security;
alter table council_verdicts enable row level security;
alter table evidence_records enable row level security;

create policy "shared read" on source_registry for select to authenticated using (true);
create policy "shared read" on company_sources for select to authenticated using (true);
create policy "shared read" on posting_sources for select to authenticated using (true);
create policy "shared read" on recruiting_entities for select to authenticated using (true);
create policy "shared read" on discovery_runs for select to authenticated using (true);
create policy "shared read" on discovery_events for select to authenticated using (true);
create policy "shared read" on posting_versions for select to authenticated using (true);
create policy "shared read" on source_health for select to authenticated using (true);
create policy "shared read" on source_policies for select to authenticated using (true);
create policy "shared read" on hiring_signals for select to authenticated using (true);
create policy "own watchlist" on company_watchlists for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own sessions" on council_sessions for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own votes" on council_votes for all to authenticated using (auth.uid() = (select user_id from council_sessions where id = session_id)) with check (auth.uid() = (select user_id from council_sessions where id = session_id));
create policy "own reviews" on council_reviews for all to authenticated using (auth.uid() = (select user_id from council_sessions where id = session_id)) with check (auth.uid() = (select user_id from council_sessions where id = session_id));
create policy "own verdicts" on council_verdicts for all to authenticated using (auth.uid() = (select user_id from council_sessions where id = session_id)) with check (auth.uid() = (select user_id from council_sessions where id = session_id));
create policy "own evidence" on evidence_records for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
alter table answer_library enable row level security;
alter table user_settings enable row level security;
create policy "own answers" on answer_library for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own settings" on user_settings for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
alter table ats_registry enable row level security;
create policy "shared read" on ats_registry for select to authenticated using (true);

-- Graph foundation (§009): per-user isolation, child tables via parent owner.
alter table workflow_runs enable row level security;
alter table node_traces enable row level security;
alter table application_events enable row level security;
alter table candidate_claims enable row level security;
alter table claim_evidence enable row level security;
alter table policy_decisions enable row level security;
alter table tool_calls enable row level security;
-- invites locked down: RLS without policies denies all except service_role.
alter table invites enable row level security;

create policy "own runs" on workflow_runs for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own events" on application_events for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own claims" on candidate_claims for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own decisions" on policy_decisions for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own tools" on tool_calls for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own traces" on node_traces for all to authenticated using (auth.uid() = (select user_id from workflow_runs where id = run_id)) with check (auth.uid() = (select user_id from workflow_runs where id = run_id));
create policy "own claim evidence" on claim_evidence for all to authenticated using (auth.uid() = (select user_id from candidate_claims where id = claim_id)) with check (auth.uid() = (select user_id from candidate_claims where id = claim_id));
alter table source_adapters enable row level security;
create policy "shared read" on source_adapters for select to authenticated using (true);
alter table public.companies add column if not exists greenhouse_snapshot_at timestamptz;

-- Serialize writes for each board and discard responses from superseded polls.
create or replace function public.reconcile_greenhouse_board(
  p_company_id uuid, p_board_token text, p_observed_at timestamptz, p_jobs jsonb
) returns table (id uuid, ats_job_id text, previous_hash text)
language plpgsql security invoker set search_path = ''
as $$
begin
  update public.companies
  set greenhouse_snapshot_at = p_observed_at
  where companies.id = p_company_id
    and companies.ats_type = 'greenhouse'
    and companies.ats_board_token = p_board_token
    and (greenhouse_snapshot_at is null or greenhouse_snapshot_at < p_observed_at);

  if not found then
    return;
  end if;

  return query
    with jobs as materialized (
      select * from jsonb_to_recordset(p_jobs) as j(
        ats_job_id text, title text, location text, url text,
        jd_text text, posted_at timestamptz, content_hash text
      )
    ),
    prior as materialized (
      select p.ats_job_id, p.content_hash
      from public.postings p join jobs j on j.ats_job_id = p.ats_job_id
      where p.company_id = p_company_id
    ),
    saved as (
      insert into public.postings (
        company_id, ats_job_id, title, location, url, jd_text, posted_at,
        content_hash, last_seen_at, last_verified_at, last_changed_at, verification
      )
      select p_company_id, j.ats_job_id, j.title, j.location, j.url, j.jd_text, j.posted_at,
             j.content_hash, p_observed_at, p_observed_at, null, 'VERIFIED'
      from jobs j
      on conflict on constraint postings_company_id_ats_job_id_key do update set
        title = excluded.title, location = excluded.location, url = excluded.url,
        jd_text = excluded.jd_text, posted_at = excluded.posted_at,
        content_hash = excluded.content_hash, last_seen_at = excluded.last_seen_at,
        last_verified_at = excluded.last_verified_at, verification = excluded.verification,
        last_changed_at = case
          when postings.content_hash is distinct from excluded.content_hash then p_observed_at
          else postings.last_changed_at
        end
      returning postings.id, postings.ats_job_id
    )
    select saved.id, saved.ats_job_id, prior.content_hash
    from saved left join prior on prior.ats_job_id = saved.ats_job_id;

  update public.postings p
  set verification = 'EXPIRED'
  where p.company_id = p_company_id
    and p.verification <> 'EXPIRED'
    and not exists (
      select 1 from jsonb_array_elements(p_jobs) j
      where j ->> 'ats_job_id' = p.ats_job_id
    );
end;
$$;

revoke execute on function public.reconcile_greenhouse_board(uuid, text, timestamptz, jsonb)
  from public, anon, authenticated;
grant execute on function public.reconcile_greenhouse_board(uuid, text, timestamptz, jsonb)
  to service_role;
-- Store fields already submitted by onboarding and application preferences.
alter table public.profiles
  add column if not exists name text,
  add column if not exists headline text,
  add column if not exists location text,
  add column if not exists work_authorization text,
  add column if not exists sponsorship_required boolean,
  add column if not exists years_experience text,
  add column if not exists education text,
  add column if not exists role_family text,
  add column if not exists remote_mode text,
  add column if not exists salary_min text,
  add column if not exists salary_max text,
  add column if not exists employment_type text,
  add column if not exists industries text,
  add column if not exists company_size text,
  add column if not exists selectivity text;

-- User-recorded outcome of a submitted application, separate from approval and receipts.
alter table public.applications
  add column if not exists outcome text
    check (outcome in ('applied', 'interviewing', 'offer', 'rejected', 'ghosted'));

-- New Supabase projects do not give public tables automatic Data API grants.
-- The dashboard uses FastAPI for data. Give database access to the backend's
-- service role only; keep browser permissions and row policies unchanged.
grant usage on schema public to service_role;
grant select, insert, update, delete on table
  public.answer_library, public.applications, public.companies,
  public.company_form_maps, public.company_watchlists, public.council_sessions,
  public.council_verdicts, public.council_votes, public.invites, public.matches,
  public.node_traces, public.posting_versions, public.postings, public.profiles,
  public.receipts, public.referral_drafts, public.referral_signals, public.resumes,
  public.status_updates, public.user_settings, public.workflow_runs
to service_role;

-- Only the controlled worker records company discovery runs and candidate events.
grant select, insert, update on public.discovery_runs to service_role;
grant select, insert on public.discovery_events to service_role;
