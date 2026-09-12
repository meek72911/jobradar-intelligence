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
