"""Collect every public ATS posting from an employer-linked official board.
Run via python -m scoutforge.registry.
No job filters, no applications; 2s minimum per host; stop that host on 429.
Logs complete boards only as 'ok', and retry incomplete boards on the next run.
"""
from __future__ import annotations

import asyncio
import csv
import datetime as dt
import html
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse
import httpx
from app.acquisition.providers import ATSProvider, _map_lever
from app.acquisition.normalize import normalize_job

REG = Path("companies.tsv")
OUT = Path(".data/registry-scan")
JOBS = OUT/"ats-jobs.jsonl"
STATUS = OUT/"ats-status.jsonl"
COVERAGE = OUT/"ats-coverage.json"
DISC = OUT/"discovered-boards.jsonl"

def configure(registry, output):
    global REG,OUT,JOBS,STATUS,COVERAGE,DISC
    REG,OUT=Path(registry),Path(output)
    OUT.mkdir(exist_ok=True,parents=True)
    JOBS,STATUS,COVERAGE,DISC=(OUT/n for n in ("ats-jobs.jsonl","ats-status.jsonl","ats-coverage.json","discovered-boards.jsonl"))

HOSTS = {
    "boards.greenhouse.io": ("greenhouse", "us"),
    "job-boards.greenhouse.io": ("greenhouse", "us"),
    "job-boards.eu.greenhouse.io": ("greenhouse", "eu"),
    "jobs.lever.co": ("lever", "us"),
    "jobs.eu.lever.co": ("lever", "eu"),
    "jobs.ashbyhq.com": ("ashby", "us"),
}
API = {
    ("greenhouse", "us"): "boards-api.greenhouse.io",
    ("greenhouse", "eu"): "boards-api.eu.greenhouse.io",
    ("lever", "us"): "api.lever.co",
    ("lever", "eu"): "api.eu.lever.co",
    ("ashby", "us"): "api.ashbyhq.com",
}
def read(path: Path):
    if not path.exists(): return
    with path.open(encoding="utf8") as f:
        for line in f:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue

def append(path: Path, records):
    with path.open("a", encoding="utf8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, default=str)+"\n")
        f.flush()
        os.fsync(f.fileno())

def board(url):
    try:
        p=urlparse(url); match=HOSTS.get(p.hostname)
        token=p.path.strip("/").split("/")[0]
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443) or not match or not re.fullmatch(r"[\w.-]+", token or ""):
            return None
        return (*match, token)
    except ValueError: return None

def make_boards(rows):
    out={}
    def add(u, idx, company, priority):
        b=board(u)
        if not b:return
        kind, region, token=b
        key=f"{kind}:{token.lower()}" if region=="us" else f"{kind}:{region}:{token.lower()}"
        x=out.setdefault(key,{"key":key,"kind":kind,"region":region,"token":token,"url":u,"ids":[],"companies":[],"priority":priority})
        if idx not in x["ids"]:x["ids"].append(idx)
        if company not in x["companies"]:x["companies"].append(company)
        x["priority"]=min(x["priority"],priority)
    for i,r in enumerate(rows):
        for u in (r.get("careers_urls") or "").split(" | ")+(r.get("website") or "").split(" | "):
            add(u.strip(),i,r["company"],r.get("priority") or "9")
    for r in read(DISC):
        idx=r.get("id")
        p=(rows[idx].get("priority") or "9") if isinstance(idx,int) and 0<=idx<len(rows) else "4"
        add(r.get("url",""),idx,r.get("company",""),p)
    return out

def job_key(board_key, raw_id, url):
    return board_key, str(raw_id if raw_id not in (None,"") else url or "")

def text_of(x):
    # Preserve authoritative HTML in raw alongside untruncated readable text.
    return html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(str(x or "")))).strip()

def normalize(x, raw, url, retrieved_at):
    kind=x["kind"]
    j=normalize_job({"company_name":x["companies"][0],"url":url},origin={"kind":kind,"payload":raw,"source_url":url})["job"]
    if kind=="greenhouse":
        j["description"]=text_of(raw.get("content"))
        j["date_posted"]=raw.get("first_published")
        j["date_status"]="first published" if j["date_posted"] else "original date unavailable"
    elif kind=="ashby":
        j["description"]=text_of(raw.get("descriptionHtml") or raw.get("descriptionPlain"))
        j["date_posted"]=raw.get("publishedAt") or raw.get("postedAt")
        j["date_status"]="published date may reflect republication"
        for loc in raw.get("secondaryLocations") or []:
            if isinstance(loc,dict) and loc.get("location") and loc["location"] not in j["locations"]:j["locations"].append(loc["location"])
    elif kind=="lever":
        pieces=[text_of(raw.get("description") or raw.get("descriptionPlain"))]
        for q in raw.get("lists") or []:
            if isinstance(q,dict):pieces.append(text_of(q.get("text"))+"\n"+text_of(q.get("content")))
        pieces.append(text_of(raw.get("additional") or raw.get("additionalPlain")))
        j["description"]="\n\n".join(z for z in pieces if z)
        cats=raw.get("categories") or {}
        for loc in cats.get("allLocations",[]) if isinstance(cats,dict) else []:
            if isinstance(loc,str) and loc and loc not in j["locations"]:j["locations"].append(loc)
        j["date_status"]="creation timestamp" if j.get("date_posted") else "original date unavailable"
    j["application_url"]=raw.get("applyUrl") or j.get("application_url") or url
    j["raw_compensation"]=raw.get("compensation") or raw.get("salaryRange") or raw.get("baseSalary") or raw.get("salaryDescription") or raw.get("pay_ranges")
    j["raw_workplace_type"]=raw.get("workplaceType") or raw.get("workplace_type") or raw.get("isRemote")
    j["jd_status"]="retrieved" if j.get("description") else "missing"
    j.update(company_name=x["companies"][0],registry_company_ids=x["ids"],board_key=x["key"],board_url=x["url"],source_url=x["url"],retrieved_at=retrieved_at,raw=raw)
    return j

class LimitedClient:
    """One worker per actual ATS API hostname, with per-host cadence."""
    def __init__(self,c,region="us"):
        self.c=c;self.region=region;self.last=0.;self.blocked=False;self.last_url=None;self.last_status=None;self.retry_after=None
    async def get(self,url,**kw):
        # Only allow fixed public ATS API endpoints. No redirects.
        p=urlparse(url)
        host=p.hostname
        if host in ("boards-api.greenhouse.io","api.lever.co") and self.region=="eu":
            url=url.replace(host,host.replace(".greenhouse.io",".eu.greenhouse.io").replace(".lever.co",".eu.lever.co"),1)
        p=urlparse(url)
        if p.scheme!="https" or p.hostname not in set(API.values()):
            raise ValueError("unsupported ATS API URL")
        if self.blocked:raise RuntimeError("ATS API paused after rate limit")
        if p.hostname=="api.ashbyhq.com" and "includeCompensation" not in url:
            url+=("&" if "?" in url else "?")+"includeCompensation=true"
        delay=2-(time.monotonic()-self.last)
        if delay>0:await asyncio.sleep(delay)
        self.last=time.monotonic()
        self.last_status=None; self.retry_after=None
        try:
            r=await self.c.get(url,timeout=12,follow_redirects=False)
        except httpx.ProxyError:
            self.blocked=True
            self.last_url=url
            raise
        self.last_url=str(r.url)
        self.last_status=r.status_code;self.retry_after=r.headers.get("retry-after")
        if r.status_code==429:
            self.blocked=True
            print("PAUSED",p.hostname,"429",r.headers.get("retry-after",""),flush=True)
        if 200 <= r.status_code < 300:
            body=r.json()
            valid=(isinstance(body,list) or isinstance(body,dict) and isinstance(body.get("data"),list)) if "lever.co" in p.hostname else isinstance(body,dict) and isinstance(body.get("jobs"),list)
            if not valid:
                raise ValueError("Unexpected ATS payload: unresolved, not an empty board")
        return r

def denied(r):
    """Do not retry access-denied employers or endpoints across runs."""
    return r.get("http_status") in (401,403) or bool(re.search(r"(?:HTTP )?(?:401 Unauthorized|403 Forbidden)",r.get("error") or "",re.I))

def checkpoint(boards):
    latest={r["key"]:r for r in read(STATUS)}
    coverage={"updated_at":dt.datetime.now(dt.timezone.utc).isoformat(),"known_boards":len(boards),"known_registry_ids":len({i for x in boards.values() for i in x["ids"] if isinstance(i,int)}),"attempted_distinct_boards":len(set(boards)&set(latest)),"ok":0,"failed":0,"partial":0,"denied_no_retry":0,"unattempted":len(set(boards)-set(latest)),"live_raw_rows":sum(r.get("saved",0) for r in read(STATUS)),"providers":{}}
    for k,x in boards.items():
        p=coverage["providers"].setdefault(x["kind"]+":"+x["region"],{"total":0,"ok":0,"failed":0,"partial":0,"unattempted":0,"denied_no_retry":0})
        p["total"]+=1
        s=latest.get(k,{}).get("status","unattempted")
        p[s]=p.get(s,0)+1
        if s!="unattempted":coverage[s]=coverage.get(s,0)+1
        if denied(latest.get(k,{})):
            p["denied_no_retry"]+=1;coverage["denied_no_retry"]+=1
    tmp=COVERAGE.with_suffix(".tmp")
    tmp.write_text(json.dumps(coverage,indent=2),encoding="utf8");tmp.replace(COVERAGE)

async def run(registry=None, output=None):
    if registry is not None:configure(registry,output)
    OUT.mkdir(exist_ok=True,parents=True)
    rows=list(csv.DictReader(REG.open(encoding="utf-8-sig"),delimiter="\t"))
    boards=make_boards(rows)
    complete={r["key"] for r in read(STATUS) if r.get("status")=="ok"}
    denied_keys={r["key"] for r in read(STATUS) if denied(r)}
    saved={job_key(r.get("board_key"),r.get("source_job_id"),r.get("canonical_url")) for r in read(JOBS)}
    attempted=set();counts={"ok":0,"failed":0,"partial":0,"saved":0}
    print("PLAN",len(rows),"boards",len(boards),"already complete",len(complete),"already saved",len(saved),flush=True)
    checkpoint(boards)
    async with httpx.AsyncClient(headers={"User-Agent":"JobRadar/1.0 public career-page research","Accept":"application/json"},limits=httpx.Limits(max_connections=10)) as c:
        clients={k:LimitedClient(c,k[1]) for k in API}
        denied_hosts={urlparse(r.get("endpoint") or "").hostname for r in read(STATUS)
                      if re.search(r"ProxyError:.*(?:403|Forbidden)",r.get("error") or "",re.I)}
        for k,lc in clients.items():
            if API[k] in denied_hosts:
                lc.blocked=True
        async def fetch_one(x,lc):
            key=x["key"]; date=dt.datetime.now(dt.timezone.utc).isoformat()
            lc.last_url=None;lc.last_status=None;lc.retry_after=None
            res=await ATSProvider().fetch(x["url"],client=lc,ats_type=x["kind"],board=x["token"])
            status=res["status"];error=res.get("diagnostics",{}).get("error","")
            data=res.get("structured_data") or []
            if status=="ok" and x["kind"]=="lever":
                offset=len(data)
                page=data
                while len(page)>=200:
                    try:
                        endpoint=f"https://api.lever.co/v0/postings/{x['token']}?mode=json&limit=200&skip={offset}"
                        r=await lc.get(endpoint);r.raise_for_status()
                        body=r.json()
                        rawjobs=body if isinstance(body,list) else body.get("data",[])
                        page=_map_lever(rawjobs)
                        ids={str(a.get("raw",{}).get("id")) for a in data}
                        if page and not any(str(a.get("raw",{}).get("id")) not in ids for a in page):
                            raise RuntimeError("pagination returned a repeated page")
                        data.extend(page);offset+=len(page)
                    except Exception as e:
                        status="partial";error=str(e);break
            records=[];normalization_errors=0
            for item in data:
                raw=item.get("raw") or {}
                url=item.get("url") or raw.get("absolute_url") or raw.get("hostedUrl") or raw.get("jobUrl") or x["url"]
                try:j=normalize(x,raw,url,date)
                except Exception as e:
                    # Do not discard a posting if canonical normalization fails.
                    j={"source_job_id":str(raw.get("id") or ""),"title":raw.get("title") or raw.get("text"),"description":text_of(raw.get("content") or raw.get("descriptionHtml") or raw.get("description") or raw.get("descriptionPlain")),"canonical_url":url,"application_url":raw.get("applyUrl") or url,"company_name":x["companies"][0],"registry_company_ids":x["ids"],"board_key":key,"board_url":x["url"],"source":x["kind"],"retrieved_at":date,"raw":raw,"normalize_error":str(e)}
                    normalization_errors+=1
                k=job_key(key,j.get("source_job_id"),j.get("canonical_url"))
                j["api_endpoint"]=lc.last_url or res.get("final_url")
                if k not in saved:
                    saved.add(k);records.append(j)
            if records:append(JOBS,records)
            if normalization_errors and status=="ok":status="partial"
            append(STATUS,[{"key":key,"ids":x["ids"],"companies":x["companies"],"status":status,"jobs":len(data),"saved":len(records),"error":error,"normalization_errors":normalization_errors,"retrieved_at":date,"endpoint":lc.last_url or res.get("final_url"),"http_status":lc.last_status,"retry_after":lc.retry_after}])
            counts[status]=counts.get(status,0)+1;counts["saved"]+=len(records)
            if status=="ok":complete.add(key)
            if sum(counts.get(k,0) for k in ("ok","failed","partial"))%20==0:
                checkpoint(boards);print("PROGRESS",counts,flush=True)
        async def lane(kindregion):
            lc=clients[kindregion]
            for x in sorted(boards.values(),key=lambda r:(r["priority"],r["key"])):
                if (x["kind"],x["region"])!=kindregion or x["key"] in complete or x["key"] in attempted or x["key"] in denied_keys:continue
                if lc.blocked:
                    # untouched blocked-host boards remain pending for a later run
                    return
                attempted.add(x["key"]);await fetch_one(x,lc)
        await asyncio.gather(*(lane(k) for k in API))
        # Generic crawler may have discovered a board linked from an official site.
        boards=make_boards(rows)
        await asyncio.gather(*(lane(k) for k in API))
    checkpoint(boards)
    print("FINAL",counts,"completed total",len(complete),"known boards",len(boards),"pending",len(set(boards)-complete),flush=True)

if __name__=="__main__":
    asyncio.run(run(os.environ.get("JOBRADAR_REGISTRY","companies.tsv"),os.environ.get("JOBRADAR_OUTPUT",".data/registry-scan")))
