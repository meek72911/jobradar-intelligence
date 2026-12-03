import json
from datetime import datetime, timedelta, timezone

import pytest

from app.workers import refresh_company_signals as worker
from tests.support import MiniDB, MiniQuery

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)


class Query(MiniQuery):
    def update(self, patch):
        self.pending_patch = patch
        return self

    def execute(self):
        if hasattr(self, "pending_patch"):
            super().update(self.pending_patch)
        return super().execute()

    def eq(self, col, val):
        if col.startswith("stats_json->>"):
            key = col.split("->>", 1)[1]
            self.rows = [r for r in self.rows if r["stats_json"].get(key) == val]
            return self
        return super().eq(col, val)

    def upsert(self, rows, on_conflict, ignore_duplicates):
        assert on_conflict == "id" and ignore_duplicates
        current_ids = {r["id"] for r in self.db.tables[self.table]}
        inserted = [r for r in rows if r["id"] not in current_ids]
        self.db.tables[self.table].extend(inserted)
        return Query(self.db, self.table, inserted)


class DB(MiniDB):
    def __init__(self):
        super().__init__({"discovery_events": [], "discovery_runs": []})

    def table(self, name):
        assert name in {"discovery_events", "discovery_runs"}
        return Query(self, name, self.tables[name])


def snapshot(*ids, day="2026-11-23", status="changed", tag="seen"):
    return {
        "status": status,
        "source_url": worker.SOURCE_URL,
        "etag": tag,
        "fingerprint": f"fingerprint-{tag}",
        "candidates": [
            {
                "evidence_id": value,
                "event_date": day,
                "publisher_url": worker.SOURCE_URL,
            }
            for value in ids
        ],
    }


def test_refresh_keeps_candidates_separate_and_dedupes_work():
    db = DB()
    first = worker.refresh_company_signals(
        db, fetch=lambda **kw: snapshot("a"), now=NOW
    )
    assert first["new_signals"] == 1
    skipped = worker.refresh_company_signals(
        db, fetch=lambda **kw: pytest.fail("not due"), now=NOW
    )
    assert skipped["status"] == "not_due"

    def changed(**kw):
        assert kw == {
            "previous_etag": "seen",
            "previous_fingerprint": "fingerprint-seen",
        }
        return snapshot("a", "b", tag="next")

    next_day = NOW + timedelta(days=1)
    second = worker.refresh_company_signals(db, fetch=changed, now=next_day)
    assert second["observed_signals"] == 2 and second["new_signals"] == 1
    stored = db.tables["discovery_events"]
    assert [r["ref_id"] for r in stored] == ["a", "b"]
    assert all(r["event_type"] == "startup_signal_needs_verification" for r in stored)
    third = worker.refresh_company_signals(
        db,
        fetch=lambda **kw: snapshot(status="unchanged", tag="next"),
        now=NOW + timedelta(days=2),
    )
    assert third["new_signals"] == 0 and len(stored) == 2


def test_failure_does_not_advance_success_cursor():
    db = DB()
    worker.refresh_company_signals(db, fetch=lambda **kw: snapshot("a"), now=NOW)

    def fails(**kw):
        raise RuntimeError("secret details must not be surfaced")

    failed = worker.refresh_company_signals(
        db, fetch=fails, now=NOW + timedelta(days=1)
    )
    assert failed["status"] == "failed" and failed["error"] == "RuntimeError"
    assert "secret" not in json.dumps(failed)

    def recovers(**kw):
        assert kw["previous_etag"] == "seen"
        return snapshot("b", tag="recover")

    third = worker.refresh_company_signals(
        db, fetch=recovers, now=NOW + timedelta(days=2)
    )
    assert third["new_signals"] == 1


@pytest.mark.parametrize("day", ["2025-11-03", "2026-12-04"])
def test_dry_run_excludes_old_and_future_events(day):
    stats = worker.refresh_company_signals(
        fetch=lambda **kw: snapshot("x", day=day), now=NOW
    )
    assert stats["observed_signals"] == stats["new_signals"] == 0


def test_apply_requires_exact_named_database(monkeypatch):
    monkeypatch.setattr(worker.settings, "supabase_url", "https://staging.supabase.co")
    monkeypatch.setattr(worker.settings, "supabase_service_key", "fake-key")
    monkeypatch.setattr(worker, "supabase", lambda: pytest.fail("must not connect"))
    with pytest.raises(SystemExit) as e:
        worker.main(["--apply", "--expect-supabase-url", "https://other.supabase.co"])
    assert e.value.code == 2
