alter table public.companies add column if not exists greenhouse_snapshot_at timestamptz;

-- Serialize writes for each board and discard responses from superseded polls.
create or replace function public.reconcile_greenhouse_board(
  p_company_id uuid, p_board_token text, p_observed_at timestamptz, p_jobs jsonb
) returns table (id uuid, ats_job_id text, previous_hash text)
language plpgsql security invoker set search_path = ''
as $$
begin
  update public.companies
  set greenhouse_snapshot_at = p_observed_at
  where companies.id = p_company_id
    and companies.ats_type = 'greenhouse'
    and companies.ats_board_token = p_board_token
    and (greenhouse_snapshot_at is null or greenhouse_snapshot_at < p_observed_at);

  if not found then
    return;
  end if;

  return query
    with jobs as materialized (
      select * from jsonb_to_recordset(p_jobs) as j(
        ats_job_id text, title text, location text, url text,
        jd_text text, posted_at timestamptz, content_hash text
      )
    ),
    prior as materialized (
      select p.ats_job_id, p.content_hash
      from public.postings p join jobs j on j.ats_job_id = p.ats_job_id
      where p.company_id = p_company_id
    ),
    saved as (
      insert into public.postings (
        company_id, ats_job_id, title, location, url, jd_text, posted_at,
        content_hash, last_seen_at, last_verified_at, last_changed_at, verification
      )
      select p_company_id, j.ats_job_id, j.title, j.location, j.url, j.jd_text, j.posted_at,
             j.content_hash, p_observed_at, p_observed_at, null, 'VERIFIED'
      from jobs j
      on conflict on constraint postings_company_id_ats_job_id_key do update set
        title = excluded.title, location = excluded.location, url = excluded.url,
        jd_text = excluded.jd_text, posted_at = excluded.posted_at,
        content_hash = excluded.content_hash, last_seen_at = excluded.last_seen_at,
        last_verified_at = excluded.last_verified_at, verification = excluded.verification,
        last_changed_at = case
          when postings.content_hash is distinct from excluded.content_hash then p_observed_at
          else postings.last_changed_at
        end
      returning postings.id, postings.ats_job_id
    )
    select saved.id, saved.ats_job_id, prior.content_hash
    from saved left join prior on prior.ats_job_id = saved.ats_job_id;

  update public.postings p
  set verification = 'EXPIRED'
  where p.company_id = p_company_id
    and p.verification <> 'EXPIRED'
    and not exists (
      select 1 from jsonb_array_elements(p_jobs) j
      where j ->> 'ats_job_id' = p.ats_job_id
    );
end;
$$;

revoke execute on function public.reconcile_greenhouse_board(uuid, text, timestamptz, jsonb)
  from public, anon, authenticated;
grant execute on function public.reconcile_greenhouse_board(uuid, text, timestamptz, jsonb)
  to service_role;
