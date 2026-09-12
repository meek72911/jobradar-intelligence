import json

import pytest

from app.lib.openrouter import TailoringError, tailor, validate_tailored


def test_validate_ok():
    out = validate_tailored({"bullets": ["a"]})
    assert out["bullets"] == ["a"] and out["summary"] == "" and out["added"] == []


def test_validate_rejects_shape():
    with pytest.raises(TailoringError):
        validate_tailored({"nope": 1})


def test_tailor_rejects_empty_input():
    with pytest.raises(TailoringError):
        import asyncio

        asyncio.run(tailor("  ", "jd"))


def test_tailor_parses_llm_output(monkeypatch):
    import app.lib.openrouter as mod

    mod.settings.openrouter_api_key = "test-key"

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{"message": {"content": json.dumps({"bullets": ["x"]})}}]
            }

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            return FakeResp()

    monkeypatch.setattr(mod.httpx, "AsyncClient", FakeClient)
    import asyncio

    out = asyncio.run(mod.tailor("resume facts", "job desc"))
    assert out["bullets"] == ["x"]
