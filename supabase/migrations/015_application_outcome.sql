-- User-recorded outcome of a submitted application, separate from approval and receipts.
alter table public.applications
  add column if not exists outcome text
    check (outcome in ('applied', 'interviewing', 'offer', 'rejected', 'ghosted'));
