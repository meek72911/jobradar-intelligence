from pathlib import Path
from uuid import uuid4

import pytest

pgserver = pytest.importorskip("pgserver")
psycopg2 = pytest.importorskip("psycopg2")

from psycopg2.extras import Json

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"


def test_greenhouse_snapshot_expiry_reopening_and_ordering(tmp_path):
    server = pgserver.get_server(str(tmp_path / "postgres"))
    with psycopg2.connect(server.get_uri()) as db, db.cursor() as cur:
        db.set_client_encoding("UTF8")
        cur.execute("create extension if not exists vector")
        cur.execute("""
            do $$ declare role_name text; begin
              foreach role_name in array array['anon', 'authenticated', 'service_role'] loop
                if not exists (select 1 from pg_roles where rolname = role_name) then
                  execute format('create role %I', role_name);
                end if;
              end loop;
            end $$;
        """)
        for migration in (
            "001_shared.sql",
            "008_scale_discovery.sql",
            "013_greenhouse_snapshots.sql",
        ):
            cur.execute((MIGRATIONS / migration).read_text())
        company_id, other_id = str(uuid4()), str(uuid4())
        cur.execute(
            "insert into companies (id, name, ats_type, ats_board_token) values "
            "(%s, 'Example', 'greenhouse', 'example'), (%s, 'Other', 'lever', 'other')",
            (company_id, other_id),
        )
        cur.execute(
            "insert into postings (company_id, ats_job_id, title) values (%s, '1', 'Other role')",
            (other_id,),
        )
        job = {
            "ats_job_id": "1",
            "title": "Engineer",
            "location": "Remote - India",
            "url": "https://job-boards.greenhouse.io/example/jobs/1",
            "content_hash": "one",
        }

        def reconcile(day, jobs, token="example"):
            cur.execute(
                "select ats_job_id, previous_hash from reconcile_greenhouse_board(%s, %s, %s, %s)",
                (company_id, token, f"2026-12-{day:02d}T00:00:00Z", Json(jobs)),
            )
            return cur.fetchall()

        assert reconcile(1, [job]) == [("1", None)]
        assert reconcile(2, [], token="old-token") == []
        cur.execute(
            "select verification from postings where company_id = %s", (company_id,)
        )
        assert cur.fetchone() == ("VERIFIED",)
        assert reconcile(3, []) == []
        assert reconcile(2, [job]) == []
        cur.execute(
            "select verification from postings where company_id = %s", (company_id,)
        )
        assert cur.fetchone() == ("EXPIRED",)
        assert reconcile(4, [job]) == [("1", "one")]
        cur.execute("select company_id::text, verification from postings")
        assert dict(cur.fetchall()) == {company_id: "VERIFIED", other_id: "UNCERTAIN"}
        cur.execute(
            "select has_function_privilege('authenticated', "
            "'reconcile_greenhouse_board(uuid,text,timestamptz,jsonb)', 'EXECUTE')"
        )
        assert cur.fetchone() == (False,)
