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
