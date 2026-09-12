-- 011_variant_slugs.sql — per-job variants need open-ended keys (was: 3 fixed values).
alter table resumes drop constraint if exists resumes_variant_key_check;
alter table resumes add constraint resumes_variant_key_check
  check (variant_key ~ '^[a-z0-9_]{1,40}$');
