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
