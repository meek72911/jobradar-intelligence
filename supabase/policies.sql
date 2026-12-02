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

-- Master-plan tables (§48): shared read, per-user isolation.
alter table source_registry enable row level security;
alter table company_sources enable row level security;
alter table posting_sources enable row level security;
alter table recruiting_entities enable row level security;
alter table discovery_runs enable row level security;
alter table discovery_events enable row level security;
alter table posting_versions enable row level security;
alter table source_health enable row level security;
alter table source_policies enable row level security;
alter table hiring_signals enable row level security;
alter table company_watchlists enable row level security;
alter table council_sessions enable row level security;
alter table council_votes enable row level security;
alter table council_reviews enable row level security;
alter table council_verdicts enable row level security;
alter table evidence_records enable row level security;

create policy "shared read" on source_registry for select to authenticated using (true);
create policy "shared read" on company_sources for select to authenticated using (true);
create policy "shared read" on posting_sources for select to authenticated using (true);
create policy "shared read" on recruiting_entities for select to authenticated using (true);
create policy "shared read" on discovery_runs for select to authenticated using (true);
create policy "shared read" on discovery_events for select to authenticated using (true);
create policy "shared read" on posting_versions for select to authenticated using (true);
create policy "shared read" on source_health for select to authenticated using (true);
create policy "shared read" on source_policies for select to authenticated using (true);
create policy "shared read" on hiring_signals for select to authenticated using (true);
create policy "own watchlist" on company_watchlists for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own sessions" on council_sessions for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own votes" on council_votes for all to authenticated using (auth.uid() = (select user_id from council_sessions where id = session_id)) with check (auth.uid() = (select user_id from council_sessions where id = session_id));
create policy "own reviews" on council_reviews for all to authenticated using (auth.uid() = (select user_id from council_sessions where id = session_id)) with check (auth.uid() = (select user_id from council_sessions where id = session_id));
create policy "own verdicts" on council_verdicts for all to authenticated using (auth.uid() = (select user_id from council_sessions where id = session_id)) with check (auth.uid() = (select user_id from council_sessions where id = session_id));
create policy "own evidence" on evidence_records for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
alter table answer_library enable row level security;
alter table user_settings enable row level security;
create policy "own answers" on answer_library for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own settings" on user_settings for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
alter table ats_registry enable row level security;
create policy "shared read" on ats_registry for select to authenticated using (true);

-- Graph foundation (§009): per-user isolation, child tables via parent owner.
alter table workflow_runs enable row level security;
alter table node_traces enable row level security;
alter table application_events enable row level security;
alter table candidate_claims enable row level security;
alter table claim_evidence enable row level security;
alter table policy_decisions enable row level security;
alter table tool_calls enable row level security;
-- invites locked down: RLS without policies denies all except service_role.
alter table invites enable row level security;

create policy "own runs" on workflow_runs for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own events" on application_events for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own claims" on candidate_claims for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own decisions" on policy_decisions for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own tools" on tool_calls for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own traces" on node_traces for all to authenticated using (auth.uid() = (select user_id from workflow_runs where id = run_id)) with check (auth.uid() = (select user_id from workflow_runs where id = run_id));
create policy "own claim evidence" on claim_evidence for all to authenticated using (auth.uid() = (select user_id from candidate_claims where id = claim_id)) with check (auth.uid() = (select user_id from candidate_claims where id = claim_id));
alter table source_adapters enable row level security;
create policy "shared read" on source_adapters for select to authenticated using (true);

-- New Supabase projects do not give public tables automatic Data API grants.
-- The dashboard uses FastAPI for data. Give database access to the backend's
-- service role only; keep browser permissions and row policies unchanged.
grant usage on schema public to service_role;
grant select, insert, update, delete on table
  public.answer_library, public.applications, public.companies,
  public.company_form_maps, public.company_watchlists, public.council_sessions,
  public.council_verdicts, public.council_votes, public.invites, public.matches,
  public.node_traces, public.posting_versions, public.postings, public.profiles,
  public.receipts, public.referral_drafts, public.referral_signals, public.resumes,
  public.status_updates, public.user_settings, public.workflow_runs
to service_role;
