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
