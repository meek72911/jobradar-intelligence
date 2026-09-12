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
