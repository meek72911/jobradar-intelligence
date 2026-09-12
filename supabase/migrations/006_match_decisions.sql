-- 006_match_decisions.sql — APPLY/REVIEW/WATCH/SKIP triage (§22).
-- matches.status gains 'watch' + 'skipped'; approved/applied still flow via gate/submit.
alter table matches drop constraint if exists matches_status_check;
alter table matches add constraint matches_status_check
  check (status in ('pending','saved','watch','skipped','approved','rejected','applied'));
