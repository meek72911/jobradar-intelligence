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
