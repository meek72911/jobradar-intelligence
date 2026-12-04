from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
from app.routes import product


def test_startup_evidence_is_signed_in_watchlist(monkeypatch):
    class Clock:
        @staticmethod
        def now(tz):
            return datetime(2026, 12, 3, tzinfo=timezone.utc)

    monkeypatch.setattr(product, "datetime", Clock)
    with TestClient(app) as client:
        assert client.get("/startups").status_code == 401
        response = client.get("/startups", headers={"Authorization": "Bearer dev:u"})
    assert response.status_code == 200
    data = response.json()
    assert data["as_of"] == "2026-12-03"
    entries = data["candidates"]
    assert entries
    assert entries[0]["tier"] == "pune"
    assert all(item["recent_signal"] and item["signal"]["source"] for item in entries)
    assert all("jobs" not in item and "board" not in item for item in entries)
    assert all("register" not in item for item in entries)
    assert any(row["name"] == "Phronesis AI Lab" for row in entries)
    assert not any(row["name"] == "Prodigal" for row in entries)
