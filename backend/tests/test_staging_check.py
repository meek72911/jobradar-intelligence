import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.workers import staging_check


@pytest.fixture
def client(monkeypatch):
    settings = SimpleNamespace(
        supabase_url="https://example.invalid", supabase_service_key="not-a-key"
    )
    monkeypatch.setattr(staging_check, "settings", settings)
    supabase = MagicMock()
    monkeypatch.setattr(staging_check, "supabase", supabase)
    return settings, supabase


def test_preflight_is_read_only_and_returns_source_count(client, capsys):
    _, supabase = client
    query = supabase.return_value.table.return_value.select.return_value
    source_query = query.eq.return_value.eq.return_value.not_.is_.return_value
    source_query.limit.return_value.execute.return_value.count = 2
    assert staging_check.main() == 0
    assert json.loads(capsys.readouterr().out) == {
        "status": "ok",
        "configured_direct_sources": 2,
    }
    select = supabase.return_value.table.return_value.select
    assert len(select.call_args_list) == 4
    assert all(call.kwargs["head"] for call in select.call_args_list)
    assert supabase.return_value.rpc.call_count == 0


def test_missing_config_does_not_connect(client, capsys):
    settings, supabase = client
    settings.supabase_url = " "
    assert staging_check.main() == 1
    assert json.loads(capsys.readouterr().out) == {"status": "configuration_error"}
    supabase.assert_not_called()


def test_missing_schema_returns_no_sensitive_error_details(client, capsys):
    _, supabase = client
    query = supabase.return_value.table.return_value.select.return_value
    query.limit.return_value.execute.side_effect = RuntimeError(
        "private connection data"
    )
    assert staging_check.main() == 1
    assert json.loads(capsys.readouterr().out) == {
        "status": "schema_check_failed",
        "table": "companies",
    }


def test_no_configured_sources_is_not_ready(client, capsys):
    _, supabase = client
    query = supabase.return_value.table.return_value.select.return_value
    source_query = query.eq.return_value.eq.return_value.not_.is_.return_value
    source_query.limit.return_value.execute.return_value.count = 0
    assert staging_check.main() == 1
    assert json.loads(capsys.readouterr().out) == {"status": "no_sources"}
