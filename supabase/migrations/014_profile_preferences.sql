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
