import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.workers import refresh

USER_ID = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def workers(monkeypatch):
    discovery = AsyncMock(
        return_value={"status": "ok", "sources": 1, "sources_ok": 1, "errors": []}
    )
    matching = AsyncMock(return_value={"matched": 2})
    monkeypatch.setattr(refresh, "run_direct_careers_discovery", discovery)
    monkeypatch.setattr(refresh, "run_matching", matching)
    monkeypatch.setattr(
        refresh,
        "settings",
        SimpleNamespace(
            supabase_url="https://example.invalid",
            supabase_service_key="test-key",
        ),
    )
    return discovery, matching


def test_refresh_runs_discovery_before_matching(workers, capsys):
    discovery, matching = workers

    async def check_discovery_then_match(user_id):
        discovery.assert_awaited_once_with(apply=True)
        assert user_id == USER_ID
        return {"matched": 0}

    matching.side_effect = check_discovery_then_match
    assert (
        refresh.main(
            ["--user-id", USER_ID, "--expect-supabase-url", "https://example.invalid"]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == {
        "user_id": USER_ID,
        "source": "direct-careers",
        "status": "ok",
        "discovery_status": "ok",
        "sources": 1,
        "sources_ok": 1,
        "matched": 0,
    }
    matching.assert_awaited_once_with(USER_ID)


@pytest.mark.parametrize(
    ("status", "board_count", "boards_ok", "outcome"),
    [
        ("ok", 0, 0, "no_sources"),
        ("failed", 1, 0, "discovery_failed"),
        ("degraded", 2, 1, "discovery_failed"),
        ("ok", 2, 1, "discovery_failed"),
    ],
)
def test_unsuccessful_discovery_skips_matching(
    workers, capsys, status, board_count, boards_ok, outcome
):
    discovery, matching = workers
    discovery.return_value = {
        "status": status,
        "sources": board_count,
        "sources_ok": boards_ok,
        "errors": [],
    }
    assert (
        refresh.main(
            ["--user-id", USER_ID, "--expect-supabase-url", "https://example.invalid"]
        )
        == 1
    )
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == outcome
    assert result["discovery_status"] == status
    matching.assert_not_awaited()


def test_discovery_errors_prevent_matching_even_when_boards_succeeded(workers, capsys):
    discovery, matching = workers
    discovery.return_value["errors"] = ["snapshot write failed"]
    assert (
        refresh.main(
            ["--user-id", USER_ID, "--expect-supabase-url", "https://example.invalid"]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().out)["status"] == "discovery_failed"
    matching.assert_not_awaited()


def test_user_id_is_explicit_and_valid(workers):
    discovery, matching = workers
    for args in ([], ["--user-id", "invalid"]):
        with pytest.raises(SystemExit) as exc:
            refresh.main(args)
        assert exc.value.code == 2
    discovery.assert_not_awaited()
    matching.assert_not_awaited()


@pytest.mark.parametrize("setting", ["supabase_url", "supabase_service_key"])
def test_missing_config_skips_all_work(workers, capsys, setting):
    discovery, matching = workers
    setattr(refresh.settings, setting, "")
    assert (
        refresh.main(
            ["--user-id", USER_ID, "--expect-supabase-url", "https://example.invalid"]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().out)["status"] == "configuration_error"
    discovery.assert_not_awaited()
    matching.assert_not_awaited()


@pytest.mark.parametrize("stage", ["discovery", "matching"])
def test_worker_errors_do_not_emit_exception_messages(workers, capsys, stage):
    worker = workers[0 if stage == "discovery" else 1]
    worker.side_effect = RuntimeError("internal connection details")
    assert (
        refresh.main(
            ["--user-id", USER_ID, "--expect-supabase-url", "https://example.invalid"]
        )
        == 1
    )
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == f"{stage}_failed"
    assert result["error"] == "RuntimeError"
    assert "internal connection details" not in result.values()
