import json
from copy import deepcopy
from datetime import date
from types import SimpleNamespace

import pytest

from app.workers import startup_intake as intake
from tests.support import MiniDB, MiniQuery

AS_OF = date(2026, 12, 3)


class Query(MiniQuery):
    def upsert(self, row, on_conflict=None, ignore_duplicates=False):
        assert on_conflict == "id" and ignore_duplicates is True
        self.db.writes.append(deepcopy(row))
        if any(r["id"] == row["id"] for r in self.db.tables[self.table]):
            return Query(self.db, self.table, [])
        return self.insert(row)


class DB(MiniDB):
    def __init__(self, rows=()):
        super().__init__({"companies": rows})
        self.writes = []

    def table(self, name):
        assert name == "companies"  # No job, contact, or other data writes.
        return Query(self, name, self.tables[name])


def records():
    return json.loads(intake.MANIFEST.read_text(encoding="utf-8"))


def plan():
    return intake.plan_startups(records(), AS_OF)


def test_seed_is_pune_first_and_counts_company_evidence_not_jobs():
    rows = plan()
    assert [r["tier"] for r in rows] == ["pune"] * 7 + ["india"]
    assert [r["recent_signal"] for r in rows] == [True] * 5 + [False] * 3
    assert [r["board"]["token"] for r in rows if r["register"]] == [
        "deepintent",
        "prodigal",
    ]


def test_clinics_on_cloud_is_funding_evidence_only():
    row = next(r for r in plan() if r["name"] == "Clinics On Cloud")
    assert row["careers_url"] == "https://clinicsoncloud.com/careers/"
    assert row["signal"]["value"] == "2026-11-01"
    assert row["board"] is None
    assert row["register"] is False


def test_approved_board_is_idempotent_and_watchlist_stays_read_only():
    db = DB([])
    assert intake.register_boards(db, plan())[-1]["status"] == "registered"
    assert intake.register_boards(db, plan())[-1]["status"] == "already_registered"
    row = db.tables["companies"][-1]
    assert row["name"] == "Prodigal"
    assert row["ats_type"] == "greenhouse" and row["ats_board_token"] == "prodigal"
    assert row["careers_url"] == "https://www.prodigaltech.com/careers"
    assert len(db.writes) == len(db.tables["companies"]) == 2


@pytest.mark.parametrize(
    "row",
    [
        {"id": "existing", "name": "Prodigal", "ats_type": "unknown"},
        {
            "id": "existing",
            "name": "Other",
            "ats_type": "greenhouse",
            "ats_board_token": "prodigal",
        },
    ],
)
def test_identity_conflict_never_overwrites(row):
    db = DB([row])
    assert intake.register_boards(db, plan())[-1]["status"] == "identity_conflict"
    assert db.tables["companies"][0] == row
    assert [r["ats_board_token"] for r in db.writes] == ["deepintent"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("owner_page", "https://other.com/careers"),
        ("ownership_link", "https://job-boards.greenhouse.io/other/jobs/123"),
        ("url", "https://job-boards.greenhouse.io.attacker.com/prodigal"),
        ("url", "http://job-boards.greenhouse.io/prodigal"),
        ("ats", "lever"),
    ],
)
def test_invalid_board_ownership_rejected(field, value):
    rows = records()
    rows[-1]["board"][field] = value
    with pytest.raises(ValueError):
        intake.plan_startups(rows, AS_OF)


def test_stale_ownership_evidence_needs_recheck():
    rows = intake.plan_startups(records(), date(2027, 1, 2))
    assert rows[-1]["board_state"] == "board_ownership_needs_recheck"
    db = DB([])
    intake.register_boards(db, rows)
    assert not db.writes


def test_apply_must_name_exact_configured_target(monkeypatch):
    monkeypatch.setattr(
        intake,
        "settings",
        SimpleNamespace(
            supabase_url="https://staging.supabase.co",
            supabase_service_key="example-key",
        ),
    )
    monkeypatch.setattr(intake, "supabase", lambda: pytest.fail("must not connect"))
    with pytest.raises(SystemExit) as exc:
        intake.main(["--apply", "--expect-supabase-url", "https://other.supabase.co"])
    assert exc.value.code == 2


def test_cli_defaults_to_dry_run(monkeypatch, capsys):
    monkeypatch.setattr(intake, "supabase", lambda: pytest.fail("must not connect"))
    assert intake.main([]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "dry-run"
    assert len(result["candidates"]) == 8


def test_ownership_embed_must_reference_the_exact_approved_board():
    rows = records()
    deepintent = next(r for r in rows if r["name"] == "DeepIntent")
    deepintent["board"]["ownership_link"] = (
        "https://boards.greenhouse.io/embed/job_board/js?for=other"
    )
    with pytest.raises(ValueError):
        intake.plan_startups(rows, AS_OF)
