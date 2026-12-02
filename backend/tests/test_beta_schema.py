"""Smoke test the clean staging schema and the Supabase roles it expects."""

from contextlib import closing
from pathlib import Path
from uuid import uuid4

import pytest

pgserver = pytest.importorskip("pgserver")
psycopg2 = pytest.importorskip("psycopg2")

from psycopg2 import sql
from psycopg2.errors import InsufficientPrivilege
from psycopg2.extras import Json

SUPABASE = Path(__file__).resolve().parents[2] / "supabase"
BOOTSTRAP = """
    do $$ declare role_name text; begin
        foreach role_name in array array['anon', 'authenticated', 'service_role'] loop
            if not exists (select 1 from pg_roles where rolname = role_name) then
                execute format('create role %I', role_name);
            end if;
        end loop;
    end $$;
    alter role service_role bypassrls;
    create schema auth;
    create table auth.users (id uuid primary key);
    create function auth.uid() returns uuid language sql stable
        as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
    grant usage on schema auth to authenticated;
"""


@pytest.fixture
def beta_cursor(tmp_path):
    server = pgserver.get_server(str(tmp_path / "postgres"))
    # The local loopback runner can reuse one cluster across test modules.
    database = sql.Identifier(f"beta_{uuid4().hex}")
    with closing(psycopg2.connect(server.get_uri())) as admin:
        admin.autocommit = True
        with admin.cursor() as cur:
            cur.execute(sql.SQL("create database {}").format(database))
            try:
                with (
                    closing(
                        psycopg2.connect(server.get_uri(), dbname=database.string)
                    ) as db,
                    db.cursor() as staging,
                ):
                    db.set_client_encoding("UTF8")
                    staging.execute(BOOTSTRAP)
                    staging.execute(
                        "select exists(select 1 from pg_available_extensions where name = 'pgcrypto')"
                    )
                    has_pgcrypto = staging.fetchone()[0]
                    for migration in sorted((SUPABASE / "migrations").glob("*.sql")):
                        migration_sql = migration.read_text()
                        if migration.name == "000_extensions.sql" and not has_pgcrypto:
                            # The pgserver build bundles vector but omits pgcrypto.
                            # PostgreSQL 16 provides the UUID function used by the schema.
                            migration_sql = migration_sql.replace(
                                "create extension if not exists pgcrypto;", ""
                            )
                        staging.execute(migration_sql)
                    staging.execute((SUPABASE / "policies.sql").read_text())
                    staging.execute("""
                        select has_table_privilege('service_role', 'applications', 'UPDATE'),
                            has_table_privilege('service_role', 'postings', 'INSERT'),
                            has_table_privilege('authenticated', 'applications', 'UPDATE'),
                            has_table_privilege('anon', 'postings', 'SELECT')
                    """)
                    assert staging.fetchone() == (True, True, False, False)
                    staging.execute("""
                        grant usage on schema public to anon, authenticated;
                        grant select, insert, update on profiles, matches to authenticated;
                    """)
                    yield staging
            finally:
                cur.execute(sql.SQL("drop database {}").format(database))


def set_user(cur, user_id):
    cur.execute("select set_config('request.jwt.claim.sub', %s, true)", (user_id,))


def assert_denied(cur, statement, params, message):
    cur.execute("savepoint denied_operation")
    with pytest.raises(InsufficientPrivilege, match=message):
        cur.execute(statement, params)
    cur.execute("rollback to savepoint denied_operation")
    cur.execute("release savepoint denied_operation")


def test_beta_schema_onboarding_rls_and_greenhouse_role(beta_cursor):
    cur = beta_cursor
    first, second = str(uuid4()), str(uuid4())
    cur.execute("insert into auth.users (id) values (%s), (%s)", (first, second))
    cur.execute(
        "insert into companies (name, ats_type, ats_board_token) "
        "values ('Fixture Company', 'greenhouse', 'fixture') returning id"
    )
    company_id = cur.fetchone()[0]
    job = {
        "ats_job_id": "fixture-job",
        "title": "Engineer",
        "location": "Remote - India",
        "url": "https://example.com/jobs/fixture",
        "content_hash": "fixture",
    }
    snapshot = (
        "select id from public.reconcile_greenhouse_board(%s, %s, current_timestamp, %s)",
        (company_id, "fixture", Json([job])),
    )
    for role in ("anon", "authenticated"):
        cur.execute(sql.SQL("set local role {}").format(sql.Identifier(role)))
        assert_denied(cur, *snapshot, "reconcile_greenhouse_board")
        cur.execute("reset role")

    cur.execute("set local role service_role")
    cur.execute(*snapshot)
    posting_id = cur.fetchone()[0]
    cur.execute("reset role")

    cur.execute("set local role authenticated")
    set_user(cur, first)
    cur.execute(
        """
        insert into profiles (
            user_id, target_roles, locations, seniority, name, headline, location,
            years_experience, education, work_authorization, sponsorship_required,
            role_family, remote_mode, salary_min, salary_max, employment_type,
            industries, company_size, selectivity
        ) values (
            %s, array['AI Engineer'], array['Pune', 'Remote'], 'mid',
            'Fixture Applicant', 'Engineer', 'Pune', '3', 'MBA', 'India', false,
            'Engineering', 'Remote', '1500000', '2500000', 'Full-time',
            'Software, Fintech', 'Startup', 'balanced'
        )
        on conflict (user_id) do update set headline = excluded.headline
        returning location, work_authorization, remote_mode, sponsorship_required
        """,
        (first,),
    )
    assert cur.fetchone() == ("Pune", "India", "Remote", False)
    cur.execute(
        """
        insert into profiles (user_id, headline) values (%s, 'Solutions Engineer')
        on conflict (user_id) do update set headline = excluded.headline
        returning headline, location
        """,
        (first,),
    )
    assert cur.fetchone() == ("Solutions Engineer", "Pune")
    cur.execute(
        "insert into matches (user_id, posting_id, status) values (%s, %s, 'saved')",
        (first, posting_id),
    )
    cur.execute("select user_id, status from matches")
    assert cur.fetchall() == [(first, "saved")]

    assert_denied(
        cur,
        "insert into profiles (user_id, location) values (%s, 'Pune')",
        (second,),
        "row-level security policy",
    )
    assert_denied(
        cur,
        "insert into matches (user_id, posting_id) values (%s, %s)",
        (second, posting_id),
        "row-level security policy",
    )

    set_user(cur, second)
    cur.execute("select user_id from profiles")
    assert cur.fetchall() == []
    cur.execute("select user_id from matches")
    assert cur.fetchall() == []
    cur.execute("update profiles set location = 'Mumbai' where user_id = %s", (first,))
    assert cur.rowcount == 0
    cur.execute("update matches set status = 'watch' where user_id = %s", (first,))
    assert cur.rowcount == 0
    cur.execute(
        "insert into profiles (user_id, location) values (%s, 'Bengaluru')", (second,)
    )
    cur.execute(
        "insert into matches (user_id, posting_id, status) values (%s, %s, 'watch')",
        (second, posting_id),
    )
    cur.execute("select user_id from profiles")
    assert cur.fetchall() == [(second,)]
    cur.execute("select user_id, status from matches")
    assert cur.fetchall() == [(second, "watch")]
