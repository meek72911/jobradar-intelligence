-- 004_saved_status.sql — adds 'saved' to matches.status for feed Save (plan item 28).
alter table matches drop constraint if exists matches_status_check;
alter table matches add constraint matches_status_check
  check (status in ('pending','saved','approved','rejected','applied'));
