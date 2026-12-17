"""Offline regressions for the complete-JD collector (no network)."""
from scoutforge.registry_ats import board, normalize, text_of, denied, LimitedClient
import asyncio

def x(kind):
    return {"kind":kind,"key":kind+":example","url":"https://jobs."+kind+".co/example","ids":[42],"companies":["Example"]}

def test_full_lever_sections_untruncated():
    raw={"id":"a","text":"CEO","hostedUrl":"https://jobs.lever.co/example/a","applyUrl":"https://jobs.lever.co/example/a/apply","description":"<p>Lead our team.</p>"+"x"*10000,"lists":[{"text":"Requirements","content":"<ul><li>Degree not necessary.</li></ul>"}],"additional":"Benefits", "createdAt":1700000000000,"categories":{"location":"London","allLocations":["London","India"]}}
    j=normalize(x("lever"),raw,raw["hostedUrl"],"now")
    assert j["title"]=="CEO" and len(j["description"])>10000
    assert "Degree not necessary" in j["description"] and "Benefits" in j["description"]
    assert j["raw"]==raw and j["registry_company_ids"]==[42]
    assert j["locations"]==["London","India"]
    assert j["application_url"]==raw["applyUrl"]

def test_greenhouse_does_not_assume_updated_date_is_original():
    raw={"id":1,"title":"Chief Financial Officer","content":"&lt;p&gt;A &amp; B&lt;/p&gt;","absolute_url":"https://job-boards.greenhouse.io/example/jobs/1","updated_at":"2026-12-17"}
    j=normalize(x("greenhouse"),raw,raw["absolute_url"],"now")
    assert j["title"]==raw["title"] and j["date_posted"] is None
    assert j["description"]=="A & B"
    assert j["raw"]==raw

def test_ashby_preserves_compensation_and_secondary_location():
    raw={"id":"abc","title":"Software Engineer","descriptionHtml":"<b>Job text</b>","jobUrl":"https://jobs.ashbyhq.com/example/abc","applyUrl":"https://jobs.ashbyhq.com/example/abc/application","publishedAt":"2026-12-01","location":"Remote","secondaryLocations":[{"location":"India"}],"compensation":{"summary":"₹15,000 monthly"}}
    j=normalize(x("ashby"),raw,raw["jobUrl"],"now")
    assert "India" in j["locations"] and j["raw_compensation"]==raw["compensation"]
    assert j["date_status"]=="published date may reflect republication"
    assert j["raw"]==raw

def test_board_only_official_https():
    assert board("https://jobs.eu.lever.co/Example/x")==("lever","eu","Example")
    assert board("https://job-boards.eu.greenhouse.io/Example/jobs/123")==("greenhouse","eu","Example")
    assert board("https://jobs.ashbyhq.com/example/xyz")==("ashby","us","example")
    assert board("https://jobs.ashbyhq.com.evil.example/test") is None
    assert board("https://user:pw@jobs.ashbyhq.com/test") is None
    assert board("http://jobs.ashbyhq.com/test") is None

def test_pagination_eu_endpoint_stays_eu_and_denial_is_not_retried():
    class Response:
        status_code=403
        headers={}
        url="https://api.eu.lever.co/v0/postings/example?mode=json&limit=200&skip=200"
    class Client:
        async def get(self,url,**kw):
            assert url==Response.url
            return Response()
    limited=LimitedClient(Client(),"eu")
    asyncio.run(limited.get("https://api.lever.co/v0/postings/example?mode=json&limit=200&skip=200"))
    assert limited.last_url==Response.url and limited.last_status==403
    assert denied({"http_status":403})
    assert denied({"error":"HTTPStatusError: Client error '401 Unauthorized' for url"})
    assert not denied({"error":"HTTPStatusError: Client error '404 Not Found' for url"})
