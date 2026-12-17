import asyncio
import json
from pathlib import Path

import httpx
import pytest

from scoutforge import registry, registry_ats, registry_web
from scoutforge.extract import extract


def write(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def fixture_registry(tmp_path):
    p=tmp_path/"companies.tsv"
    p.write_text("company\twebsite\tcareers_urls\tscan_state\nAcme\thttps://acme.example/\thttps://jobs.lever.co/acme\texcluded_company\nOther\thttps://other.example/\t\tnew\n")
    return p


def test_native_structured_extraction_not_truncated():
    text="long description " * 1500
    raw={"@type":"JobPosting","title":"Bookkeeper","url":"https://acme.com/jobs/123","description":text,"datePosted":"2026-12-10"}
    page='<html><script type="application/ld+json">'+json.dumps(raw)+'</script></html>'
    j=extract("https://acme.com/jobs/123",page).jobs[0]
    assert j.description==text.strip()
    assert j.date_posted=="2026-12-10"
    assert j.raw==raw


def test_export_full_jds_no_title_or_company_filter(tmp_path):
    p=fixture_registry(tmp_path)
    out=tmp_path/"out"
    registry.prepare(p,out)
    registry_ats.configure(p,out)
    assert "lever:acme" in registry_ats.make_boards(registry.load_registry(p))
    text="Long requirements and responsibilities. " * 1000
    base={"company_name":"Acme","board_key":"lever:acme","source_job_id":"1","title":"CEO","description":text,"jd_status":"retrieved","raw":{"description":text}}
    write(out/"ats-jobs.jsonl",[base,{**base,"description":"old partial","jd_status":"partial"},{**base,"source_job_id":"2","title":"Yoga Instructor"}])
    write(out/"web-jobs.jsonl",[{"record_key":"same","title":"Artist","description":"listing snippet","description_complete":False},
                               {"record_key":"same","title":"Artist","description":text,"description_complete":True}])
    write(out/"ats-status.jsonl",[{"key":"lever:acme","ids":[0],"status":"ok"}])
    write(out/"web-status.jsonl",[{"id":1,"status":"network_denied"}])
    result=registry.export(out,p)
    got=[json.loads(line) for line in (out/"all-jobs.jsonl").read_text().splitlines()]
    assert {j["title"] for j in got}=={"CEO","Yoga Instructor","Artist"}
    assert all(j["description"]==text for j in got)
    assert all("source_record" in j and "raw" not in j for j in got)
    assert result["registry_rows_with_source_attempt"]==2
    assert result["exported_source_identities"]==3
    assert result["raw_source_records"]=={"ats":3,"web":2}
    assert json.loads((out/"ats-jobs.jsonl").read_text().splitlines()[0])["raw"]["description"]==text


def test_resume_rejects_reordered_or_changed_input(tmp_path):
    p=fixture_registry(tmp_path)
    out=tmp_path/"out"
    registry.prepare(p,out)
    registry.prepare(p,out)
    p.write_text(p.read_text()+"Third\t\t\n")
    with pytest.raises(ValueError,match="Registry changed"):
        registry.prepare(p,out)


def test_source_queue_aliases_keep_unknown_domain_unknown(tmp_path):
    p=tmp_path/"queue.tsv"
    p.write_text("company\tsource_url\tsource_website\tsource_linked_website\tcareers_url\twebsite\n"
                 "Named\thttps://accelerator.example/portfolio\tstartup.example\t\t\t\n"
                 "ATS\thttps://accelerator.example/portfolio\t\tjobs.lever.co/acme\t\t\n"
                 "Unresolved\thttps://accelerator.example/portfolio\t\t\t\t\n"
                 "Resolved\thttps://accelerator.example/portfolio\twrong.example\t\tresolved.example/careers\thttps://resolved.example\n")
    rows=registry.load_registry(p)
    assert rows[0]["website"]=="https://startup.example"
    assert rows[1]["website"]=="https://jobs.lever.co/acme"
    assert rows[2]["website"]==rows[2]["careers_urls"]==""
    assert rows[2]["source_url"]=="https://accelerator.example/portfolio"
    assert rows[3]["website"]=="https://resolved.example"
    assert rows[3]["careers_urls"]=="https://resolved.example/careers"
    registry_ats.configure(p,tmp_path/"out")
    assert registry_ats.make_boards(rows)["lever:acme"]["ids"]==[1]
    assert registry_web.split_urls(rows[0]["website"])==["https://startup.example"]


def test_allow_append_preserves_registry_identity_and_existing_journals(tmp_path):
    p=fixture_registry(tmp_path)
    out=tmp_path/"out"
    registry.prepare(p,out)
    write(out/"web-status.jsonl",[{"id":0,"status":"retrieved"}])
    prefix=p.read_bytes()
    p.write_bytes(prefix+b"Third\t\t\tnew\n")
    assert len(registry.prepare(p,out,allow_append=True))==3
    assert json.loads((out/"registry-manifest.json").read_text())["previous_rows"]==2
    assert list(registry.records(out/"web-status.jsonl"))[0][1]["id"]==0
    p.write_bytes(p.read_bytes().replace(b"Acme",b"Other",1)+b"Fourth\t\t\tnew\n")
    with pytest.raises(ValueError,match="Registry changed"):
        registry.prepare(p,out,allow_append=True)


def test_dns_failure_is_not_missing_url_or_no_jobs(tmp_path):
    class Failing:
        async def fetch(self,url,roots):
            raise RuntimeError("dns-failure")
    result=asyncio.run(registry_web.crawl(registry_web.Store(tmp_path),Failing(),
                        {"company":"Acme","_i":0},["https://acme.com"],10))
    assert result["status"]=="dns_unavailable"
    assert result["pages"]==0 and result["failure_kinds"]=={"dns_unavailable":1}


def test_homepage_only_is_not_successful_career_page_retrieval(tmp_path):
    class Homepage:
        async def fetch(self,url,roots):
            return "<html><h1>Acme home</h1></html>",url
    result=asyncio.run(registry_web.crawl(registry_web.Store(tmp_path),Homepage(),
                        {"company":"Acme","_i":0},["https://acme.com/home"],10))
    assert result["status"]=="no_career_page_found" and result["career_pages"]==0


def test_manual_evidence_preserves_full_capture_or_partial_flag_and_is_idempotent(tmp_path):
    p=fixture_registry(tmp_path)
    out=tmp_path/"out"
    registry.prepare(p,out)
    manual=tmp_path/"observed.jsonl"
    original={"company":"Acme","title":"Software Intern","official_url":"https://acme.example/careers/intern",
              "apply_url":"https://acme.example/apply","location":"Remote India","original_date":"2026-12-14",
              "description":"Full source text"*1500,"source_evidence":"Employer page observed Dec 17","description_complete":True}
    snippet={**original,"title":"Designer","description":"Summary only","description_status":"summary","description_complete":True}
    write(manual,[original,snippet])
    assert registry.import_manual_evidence(manual,p,out)==2
    assert registry.import_manual_evidence(manual,p,out)==0
    report=registry.export(out,p)
    jobs=[r for _,r in registry.records(out/"all-jobs.jsonl")]
    assert report["raw_source_records"]=={"manual":2}
    assert report["registry_rows_with_manual_evidence"]==1
    bytitle={j["title"]:j for j in jobs}
    assert bytitle["Software Intern"]["description"]==original["description"]
    assert bytitle["Software Intern"]["description_complete"] is True
    assert bytitle["Software Intern"]["source"]=="manual_evidence"
    assert bytitle["Software Intern"]["date_posted"]=="2026-12-14"
    assert bytitle["Designer"]["description_complete"] is False
    assert list(registry.records(out/"manual-jobs.jsonl"))[0][1]["raw"]==original
    write(manual,[{**original,"company":"Not in registry"}])
    with pytest.raises(ValueError,match="exactly one registry row"):
        registry.import_manual_evidence(manual,p,out)


def test_web_fetch_robots_and_unfiltered_jd(tmp_path,monkeypatch):
    monkeypatch.setattr(registry_web,"resolve_public",lambda host:"93.184.216.34")
    text="Responsibilities and qualifications. " * 600
    job={"@type":"JobPosting","title":"Operations Assistant","description":text,"url":"https://acme.com/jobs/123","datePosted":"2026-12-17"}
    visited=[]
    def handler(request):
        visited.append(request.url.path)
        if request.url.path=="/robots.txt":
            return httpx.Response(200,text="User-agent: *\nDisallow: /private\n")
        if request.url.path=="/careers":
            return httpx.Response(200,headers={"content-type":"text/html"},text='<html><a href="/jobs/123">Operations Assistant</a><a href="https://apply.workable.com/acme/">Other openings</a></html>')
        if request.url.path=="/jobs/123":
            return httpx.Response(200,headers={"content-type":"text/html"},text='<html><script type="application/ld+json">'+json.dumps(job)+'</script></html>')
        raise AssertionError(str(request.url))
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client=registry_web.PublicClient(http,1,0)
            store=registry_web.Store(tmp_path)
            result=await registry_web.crawl(store,client,{"company":"Acme","_i":0},["https://acme.com/careers"],20)
            assert result["status"]=="retrieved"
            with pytest.raises(RuntimeError,match="robots disallowed"):
                await client.fetch("https://acme.com/private",{"acme.com"})
    asyncio.run(run())
    assert "/private" not in visited
    jobs=list(registry.records(tmp_path/"web-jobs.jsonl"))
    assert len(jobs)==1
    assert jobs[0][1]["description"]==text.strip()
    assert jobs[0][1]["date_posted"]=="2026-12-17"
    assert list(registry.records(tmp_path/"discovered-boards.jsonl"))[0][1]["url"]=="https://apply.workable.com/acme"


def test_interrupted_journal_repaired_before_resume(tmp_path):
    p=fixture_registry(tmp_path)
    out=tmp_path/"out"
    registry.prepare(p,out)
    journal=out/"web-jobs.jsonl"
    journal.write_bytes(b'{"first":1}\n{"partial":')
    registry.prepare(p,out)
    assert journal.read_bytes()==b'{"first":1}\n'
    assert (out/"web-jobs.jsonl.interrupted").read_bytes()==b'{"partial":\n'
    journal.write_bytes(b'{"first":1}')
    registry.prepare(p,out)
    assert journal.read_bytes()==b'{"first":1}\n'


def test_legacy_browser_refuses_off_allowlist_before_dns():
    from scoutforge.browser import BrowserFetcher

    bf=BrowserFetcher(allow_regs={"site.test"},overrides={"site.test":"127.0.0.1","tracker.test":"127.0.0.1"})
    assert bf._vet("http://site.test:1234/page",allow_private=True)
    assert not bf._vet("http://tracker.test/pixel",allow_private=True)
    assert not bf._vet("http://u:p@site.test/page",allow_private=True)
