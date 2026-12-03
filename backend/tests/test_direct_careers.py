from hashlib import sha256
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from app.workers import direct_careers as worker

PATH = "/jobs/genai-engineer"
INDEX = '<a class="role-card" href="/jobs/genai-engineer">GenAI Engineer</a>'
BODY = (
    "Build GenAI applications with RAG and Python. "
    "0 to 3 years of experience with LLMs. Work on workflow automation. "
    + "Structured evidence is reviewed at the official detail page. "
    * 5
)
DETAIL = (
    "<h1>GenAI Engineer</h1><span class='meta-chip'>Engineering</span>"
    "<span class='meta-chip'>Pune</span><span class='meta-chip'>Full-time</span>"
    f"<section class='role-body'>{BODY}</section><a href='{PATH}/apply'>Apply</a>"
)


def test_direct_source_stores_stable_url_and_facts_not_job_description():
    row = worker.record_from_detail(PATH, DETAIL)
    url = worker.ROOT + PATH
    assert row["url"] == url and row["location"] == "Pune"
    assert row["ats_job_id"] == "direct:" + sha256(url.encode()).hexdigest()
    assert "0 to 3 years of experience" in row["jd_text"]
    assert "Python" in row["jd_text"] and BODY not in row["jd_text"]


@pytest.mark.parametrize(
    "href",
    [
        "https://job-boards.greenhouse.io/t/jobs/1",
        "//example.org/jobs/abc",
        "/jobs/a/apply",
        "/jobs/foo?other=1",
    ],
)
def test_index_never_accepts_board_or_unexpected_paths(href):
    with pytest.raises(ValueError):
        worker.paths_from_index(f"<a class='role-card' href='{href}'>Role</a>")


def test_published_detail_needs_opening_evidence():
    with pytest.raises(ValueError):
        worker.record_from_detail(
            PATH, DETAIL.replace(BODY, BODY + " Applications are closed.")
        )
    with pytest.raises(ValueError):
        worker.record_from_detail(
            PATH, DETAIL.replace(PATH + "/apply", "https://other.example/apply")
        )


@pytest.mark.asyncio
async def test_only_official_index_and_current_detail_gets(monkeypatch):
    seen = []

    async def skip_delay(_):
        pass

    monkeypatch.setattr(worker.asyncio, "sleep", skip_delay)

    def handler(request):
        seen.append(request.url.path)
        assert request.url.host == "careers.tmlc.in" and request.method == "GET"
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html; charset=utf-8"},
            text={"/": INDEX, PATH: DETAIL}[request.url.path],
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert len(await worker.collect(client=client)) == 1
    assert seen == ["/robots.txt", "/", PATH]


@pytest.mark.asyncio
async def test_robots_denial_aborts_before_index():
    def handler(request):
        assert request.url.path == "/robots.txt"
        return httpx.Response(200, text="User-agent: *\nDisallow: /")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="disallows"):
            await worker.collect(client=client)


@pytest.mark.asyncio
async def test_dry_run_and_failed_snapshot_never_open_database(monkeypatch):
    db = Mock()
    monkeypatch.setattr(worker, "supabase", db)
    collection = AsyncMock(return_value=[worker.record_from_detail(PATH, DETAIL)])
    monkeypatch.setattr(worker, "collect", collection)
    assert (await worker.run_direct_careers_discovery())["jobs"] == 1
    collection.side_effect = RuntimeError("not safe to disclose")
    result = await worker.run_direct_careers_discovery(apply=True)
    assert result["status"] == "failed" and result["errors"] == ["RuntimeError"]
    db.assert_not_called()


@pytest.mark.asyncio
async def test_apply_preserves_provenance_and_uses_stable_key(monkeypatch):
    role = worker.record_from_detail(PATH, DETAIL)
    db = Mock()
    monkeypatch.setattr(worker, "supabase", lambda: db)
    monkeypatch.setattr(worker, "collect", AsyncMock(return_value=[role]))
    result = await worker.run_direct_careers_discovery(apply=True)
    assert result["status"] == "ok" and result["jobs"] == 1
    calls = db.table.return_value.upsert.call_args_list
    assert calls[0].args[0]["source"] == "direct-careers"
    assert calls[0].kwargs["ignore_duplicates"] is True
    assert calls[1].args[0][0]["ats_job_id"] == role["ats_job_id"]
    assert calls[1].args[0][0]["verification"] == "VERIFIED"
