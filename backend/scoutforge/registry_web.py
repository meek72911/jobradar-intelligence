"""Collect every discoverable public career JD before any candidate filtering.

Run via python -m scoutforge.registry. This is a
read-only local crawler; it never submits forms, sends e-mail, signs in or
bypasses robots/access controls. Known ATS boards are emitted to the separate
ATS collector; generic sites are traversed here.
"""
from __future__ import annotations
import argparse, asyncio, collections, datetime, hashlib, html, ipaddress, json, os, re, time
from pathlib import Path
from urllib.parse import urljoin, urlparse, urldefrag
from urllib.robotparser import RobotFileParser

import httpx
from app.acquisition.normalize import normalize_job
from app.acquisition.providers import extract_ld_jobpostings
from app.people.safefetch import resolve_public
from app.acquisition.career_collect import ATS as ATS_DOMAINS
from .registry_input import load_registry, split_source_urls

UA = "JobRadar/2.0 (public career-page research)"
EXTERNAL = ("ycombinator.com", "wellfound.com", "linkedin.com", "indeed.com", "producthunt.com", "crunchbase.com", "glassdoor.com", "naukri.com", "github.com", "facebook.com", "instagram.com", "twitter.com", "x.com", "docs.google.com", "forms.gle", "tally.so", "typeform.com", "google.com")
ATS = {
    "boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse",
    "job-boards.eu.greenhouse.io": "greenhouse_eu", "jobs.lever.co": "lever", "jobs.eu.lever.co": "lever_eu", "jobs.ashbyhq.com": "ashby",
    "apply.workable.com": "workable", "jobs.smartrecruiters.com": "smartrecruiters",
    "jobs.dover.com": "dover",
}

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def host(url):
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""

def safe(url):
    try:
        p = urlparse(url)
        h = p.hostname or ""
        if p.scheme not in ("http", "https") or not h or p.username or p.password or p.port not in (None, 80, 443) or "." not in h or h.endswith((".local", ".internal", ".localhost", ".test")):
            return False
        try:
            return ipaddress.ip_address(h).is_global
        except ValueError:
            return True
    except (ValueError, TypeError):
        return False

def base_host(url):
    h = host(url)
    for prefix in ("www.", "careers.", "career.", "jobs.", "job.", "join.", "work."):
        if h.startswith(prefix):
            return h.removeprefix(prefix)
    return h

def related(url, seeds):
    b = base_host(url)
    return any(b == s or b.endswith("." + s) for s in seeds)

def external(url):
    h = host(url)
    return any(h == x or h.endswith("." + x) for x in EXTERNAL)

def board(url):
    if not safe(url):
        return None
    p = urlparse(url)
    h = host(url)
    typ = ATS.get(h)
    token = p.path.strip("/").split("/")[0]
    if typ and re.fullmatch(r"[\w.-]+",token or ""):
        return typ + ":" + token.lower(), p.scheme + "://" + p.netloc + "/" + token
    if h.endswith((".myworkdayjobs.com", ".bamboohr.com", ".breezy.hr", ".recruitee.com", ".teamtailor.com", ".jobs.personio.de", ".jobs.personio.com")):
        return "other:" + h, url
    if any(h == suffix or h.endswith("." + suffix) for suffix in ATS_DOMAINS):
        return "unsupported:" + h + ":" + token.lower(), url
    return None

def clean_url(u, base=""):
    try:
        return urldefrag(urljoin(base, u.strip()))[0]
    except (TypeError, ValueError, AttributeError):
        return ""

def split_urls(text):
    return [u for u in split_source_urls(text) if safe(u)]

def read_jsonl(path):
    if path.exists():
        with path.open(encoding="utf8") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue

def access_failure(message):
    """Distinguish permanent access refusal from temporary reachability."""
    if re.search(r"dns[- ](?:failure|unavailable)|(?:name or service not known|temporary failure in name resolution|nodename nor servname provided)",message,re.I):
        return "dns_unavailable"
    if re.search(r"ProxyError:.*(?:403|Forbidden)", message,re.I):
        return "network_denied"
    if re.search(r"robots (?:disallowed|unavailable HTTP (?:401|403))|HTTPStatusError:.*(?:401 Unauthorized|403 Forbidden)|host paused",message,re.I):
        return "access_denied"
    if re.search(r"(?:ReadTimeout|ConnectTimeout|NetworkError|ConnectError|RemoteProtocolError|HTTP (?:408|429|50[0234]))",message,re.I):
        return "transient"
    return "other"

def strip_markup(s):
    if not isinstance(s, str):
        return ""
    s = html.unescape(s)
    s = re.sub(r"(?i)</?(?:p|div|section|li|ul|ol|h[1-6]|br|hr|tr|blockquote)(?:\s[^>]*)?>", "\n", s)
    return html.unescape(re.sub(r"<[^>]+>", "",s)).strip()

class Store:
    def __init__(self, out):
        self.out = out
        self.out.mkdir(parents=True,exist_ok=True)
        self.counts=collections.Counter()
        self.seen=set()
        for j in read_jsonl(out/"web-jobs.jsonl"):
            if j.get("record_key"):
                self.seen.add((j["record_key"], self.fingerprint(j)))
        self.boards=set((r.get("key"),r.get("id")) for r in read_jsonl(out/"discovered-boards.jsonl"))
    @staticmethod
    def fingerprint(j):
        data = {k:j.get(k) for k in ("title", "description", "application_url", "date_posted", "locations", "jd_status", "raw")}
        return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    def append(self, name, obj):
        with (self.out/name).open("a",encoding="utf8") as f:
            f.write(json.dumps(obj,ensure_ascii=False,default=str)+"\n")
    def job(self,r,source,obj):
        # Preserve the whole discovered job object plus its provider payload.
        # Normalization of JSON-LD may truncate; explicitly retain full JD.
        payload=obj.get("raw") if isinstance(obj.get("raw"),dict) else obj
        kind=obj.get("kind") or ("jsonld" if (payload.get("@type")=="JobPosting" or "JobPosting" in (payload.get("@type") or [])) else "html")
        direct=clean_url(obj.get("url") or obj.get("canonical_url") or obj.get("application_url") or payload.get("url") or source,source)
        normalized=normalize_job({"company_name":r["company"],"url":direct},origin={"kind":kind,"payload":payload if kind=="jsonld" else obj,"source_url":source})["job"]
        j={**normalized, **{k:v for k,v in obj.items() if k!="raw" and v is not None and v!="" and v!=[]}}
        j["company_name"]=r["company"]
        j["registry_id"]=r["_i"]
        j["source_url"]=source
        j["retrieved_at"]=now()
        j["canonical_url"]=direct
        j["application_url"]=clean_url(j.get("application_url") or payload.get("url") or direct,source)
        # Do not strip/shorten the provider description; plain text plus raw.
        orig=payload.get("description") or j.get("description") or ""
        j["description"]=obj.get("description") or (strip_markup(orig) if kind=="jsonld" else (j.get("description") or ""))
        j["raw"]=payload
        j["jd_status"]="missing" if not j["description"] else ("partial" if obj.get("description_complete") is False else "retrieved")
        jid=j.get("source_job_id") or payload.get("identifier") or payload.get("id") or ""
        if isinstance(jid,dict):
            jid=jid.get("value") or jid.get("name") or ""
        # Many separate roles share a careers page; include title in fallback.
        rkey=hashlib.sha256((str(r["_i"])+"\0"+str(jid or direct)+"\0"+str(j.get("title") or payload.get("title") or "")).encode()).hexdigest()
        j["record_key"]=rkey
        fingerprint=(rkey,self.fingerprint(j))
        if fingerprint in self.seen:
            return 0
        self.seen.add(fingerprint)
        self.append("web-jobs.jsonl",j)
        self.counts["jobs"]+=1
        if j["description"]: self.counts["with_jd"]+=1
        if j["jd_status"]=="retrieved":self.counts["complete_jd"]+=1
        return 1
    def board(self,r,url):
        bt=board(url)
        if not bt or (bt[0],r["_i"]) in self.boards:
            return
        self.boards.add((bt[0],r["_i"]))
        self.append("discovered-boards.jsonl",{"company":r["company"],"id":r["_i"],"key":bt[0],"url":bt[1],"discovered_at":now()})
        self.counts["discovered_boards"]+=1

class PublicClient:
    def __init__(self, client, concurrency, delay):
        self.client=client
        self.sem=asyncio.Semaphore(concurrency)
        self.locks={}
        self.last={}
        self.paused=set()
        self.rules={}
        self.robot_locks={}
        self.delay=delay
        self.requests=0
        self.vetted=set()

    async def get(self, url):
        # Validate DNS for public sites, keep HTTPX's configured proxy and
        # TLS verification; never switch routes to evade a refusal.
        h=host(url)
        if h in self.paused:
            raise RuntimeError("host paused after rate limit/access denial")
        if h not in self.vetted:
            await asyncio.to_thread(resolve_public, h)
            self.vetted.add(h)
        try:
            async with self.client.stream("GET",url,follow_redirects=False) as response:
                if response.status_code in (401,403,429):
                    self.paused.add(h)
                buf=bytearray()
                async for chunk in response.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf)>4*1024*1024:
                        raise RuntimeError("response exceeds 4 MiB: unresolved")
                return httpx.Response(response.status_code,headers=response.headers,content=bytes(buf),request=response.request)
        except httpx.ProxyError:
            self.paused.add(h)
            raise

    async def request(self,url,roots,*,delay=None):
        for _ in range(5):
            if not safe(url) or not related(url,roots) or external(url) or board(url):
                raise RuntimeError("unsafe/unrelated/ATS redirect or request")
            # Re-evaluate rules for every redirected path, not just the
            # seed's origin: the target may disallow a particular location.
            rp,redirect_delay=await self.robots(url,roots)
            if not rp.can_fetch(UA,url):
                raise RuntimeError("robots disallowed")
            delay=max(delay or self.delay,redirect_delay)
            h=host(url)
            if h in self.paused:
                raise RuntimeError("host paused after rate limit/access denial")
            async with self.locks.setdefault(h,asyncio.Lock()):
                wait=(self.delay if delay is None else max(delay,self.delay))-(time.monotonic()-self.last.get(h,0.0))
                if wait>0:
                    await asyncio.sleep(wait)
                self.last[h]=time.monotonic()
                async with self.sem:
                    self.requests+=1
                    resp=await self.get(url)
                if resp.status_code==429:
                    self.paused.add(h)
            if resp.is_redirect and resp.headers.get("location"):
                target=clean_url(resp.headers["location"],url)
                if board(target):
                    return resp, target
                url=target
                continue
            return resp,str(resp.url)
        raise RuntimeError("redirect limit")
    async def robots(self,url,roots):
        p=urlparse(url); origin=p.scheme+"://"+p.netloc
        if origin in self.rules:
            return self.rules[origin]
        async with self.robot_locks.setdefault(origin,asyncio.Lock()):
            if origin in self.rules:
                return self.rules[origin]
            # Fetch robots directly one time, don't recursively follow robots
            # redirects; treat unavailable authority conservatively.
            robot_url=origin+"/robots.txt"
            h=host(robot_url)
            if h in self.paused:
                raise RuntimeError("host paused after rate-limit")
            async with self.locks.setdefault(h,asyncio.Lock()):
                wait=self.delay-(time.monotonic()-self.last.get(h,0))
                if wait>0:await asyncio.sleep(wait)
                self.last[h]=time.monotonic()
                async with self.sem:
                    self.requests+=1
                    resp=await self.get(robot_url)
                if resp.status_code==429:self.paused.add(h)
            if resp.is_redirect:
                target=clean_url(resp.headers.get("location",""),robot_url)
                if safe(target) and related(target,roots) and not external(target) and not board(target):
                    # Allow one robots redirect, keeping same pacing.
                    h2=host(target)
                    async with self.locks.setdefault(h2,asyncio.Lock()):
                        wait=self.delay-(time.monotonic()-self.last.get(h2,0))
                        if wait>0:await asyncio.sleep(wait)
                        self.last[h2]=time.monotonic()
                        async with self.sem:
                            self.requests+=1
                            resp=await self.get(target)
                else:raise RuntimeError("robots unrelated redirect")
            if resp.status_code not in (200,404,410):
                raise RuntimeError("robots unavailable HTTP "+str(resp.status_code))
            rp=RobotFileParser()
            rp.parse(resp.text.splitlines() if resp.status_code==200 else [])
            delay=rp.crawl_delay(UA) or rp.crawl_delay("*") or self.delay
            # Respect declared delay, but leave extremely slow sources for
            # manual follow-up rather than waiting arbitrarily long.
            if delay>30:raise RuntimeError("crawl delay exceeds 30s run budget")
            self.rules[origin]=(rp,delay)
            return rp,delay
    async def fetch(self,url,roots):
        if not safe(url) or not related(url,roots) or external(url) or board(url):
            raise RuntimeError("not a public related employer URL")
        rp,delay=await self.robots(url,roots)
        if not rp.can_fetch(UA,url):
            raise RuntimeError("robots disallowed")
        for attempt in range(2):
            try:
                resp,final=await self.request(url,roots,delay=delay)
                if board(final):
                    return None,final
                if resp.status_code in (408,500,502,503,504) and attempt==0:
                    await asyncio.sleep(2)
                    continue
                resp.raise_for_status()
                if not ("html" in resp.headers.get("content-type","").lower() or "<html" in resp.text[:2048].lower()):
                    raise RuntimeError("not an HTML career page")
                return resp.text,final
            except (httpx.TimeoutException,httpx.NetworkError):
                if attempt:raise
                await asyncio.sleep(1)

def extract_page(content,url):
    # career_collect is developed independently; the fallback always preserves
    # complete JSON-LD descriptions even when other extraction is unavailable.
    try:
        from app.acquisition.career_collect import extract_career_page
        return extract_career_page(content,url)
    except ImportError:
        from lxml import html as lh
        root=lh.fromstring(content)
        result={"career_urls":[],"role_urls":[],"ats_urls":[],"next_urls":[],"jobs":[]}
        for e in extract_ld_jobpostings(content):
            raw=e["raw"]
            result["jobs"].append({"title":raw.get("title"),"description":strip_markup(raw.get("description")),"url":raw.get("url") or url,"raw":raw})
        for a in root.xpath("//a[@href]"):
            u=clean_url(a.get("href"),url);txt=" ".join(a.itertext()).strip()
            if board(u):
                result["ats_urls"].append(u);continue
            path=urlparse(u).path
            if re.search(r"/(?:jobs?|careers?|openings?|positions?|vacancies)/[^/]+",path,re.I):
                result["role_urls"].append(u)
            elif re.search(r"career|jobs|hiring|join.our.team|work.with.us|openings|vacancies",txt+" "+path,re.I):
                result["career_urls"].append(u)
            if a.get("rel")=="next":result["next_urls"].append(u)
        return result

async def crawl(store,client,r,seeds,limit):
    roots={base_host(u) for u in seeds if not external(u) and not board(u)}
    q=collections.deque(seeds);queued=set(seeds);seen=set();errs=[];pages=0;jobs=0;boards=0
    career_discovered=False;probe_added=False;js_shells=0;career_pages=0;closed_signals=0;homepage=seeds[0] if seeds else ""
    def push(url,base,kind):
        nonlocal boards,career_discovered
        u=clean_url(url,base)
        if board(u):
            store.board(r,u);boards+=1;return
        if not safe(u) or external(u) or not related(u,roots) or u in queued:
            return
        p=urlparse(u)
        if re.search(r"\.(?:pdf|jpg|jpeg|png|svg|zip|mp4|docx?|xlsx?)$",p.path,re.I):
            return
        if re.search(r"/(?:apply|sign-in|login|register|candidate|contact)(?:/|$)",p.path,re.I):
            return
        queued.add(u);q.append(u)
        if kind=="career":career_discovered=True
    while q and len(seen)<limit:
        u=q.popleft()
        if u in seen:continue
        seen.add(u)
        try:
            content,final=await client.fetch(u,roots)
            if board(final):
                store.board(r,final);boards+=1;continue
            if content is None:continue
            pages+=1;seen.add(final)
            data=extract_page(content,final)
            if data.get("js_shell"):
                js_shells+=1
            if data.get("page_kind") in {"career_listing","role_detail"} or data.get("jobs"):
                career_pages+=1
            if data.get("closed_signal"):
                closed_signals+=1
            for obj in data.get("jobs",[]):
                if isinstance(obj,dict):
                    jobs+=store.job(r,final,obj)
            for kind,label in (("ats_urls","ats"),("role_urls","role"),("next_urls","role"),("career_urls","career")):
                for nxt in data.get(kind,[]):
                    if isinstance(nxt,str):push(nxt,final,label)
            if not q and not jobs and not boards and not career_discovered and not probe_added and not urlparse(homepage).path.strip("/"):
                probe_added=True
                push("/careers",final,"career");push("/jobs",final,"career")
        except Exception as e:
            errs.append({"url":u,"error":f"{type(e).__name__}: {str(e)[:400]}"})
            store.append("failed-pages.jsonl",{"id":r["_i"],"company":r["company"],"url":u,"error":errs[-1]["error"],"at":now()})
    # A page fetch is evidence of retrieval, not proof there are no openings.
    failures=collections.Counter(access_failure(e["error"]) for e in errs)
    if q:state="partial_budget"
    elif pages:state="partial_errors" if errs else ("js_shell_unresolved" if js_shells else ("retrieved" if career_pages or jobs or boards else "no_career_page_found"))
    elif boards and not errs:state="ats_discovered"
    elif failures and len(failures)==1 and "network_denied" in failures:state="network_denied"
    elif failures and len(failures)==1 and "access_denied" in failures:state="access_denied"
    elif failures and len(failures)==1 and "dns_unavailable" in failures:state="dns_unavailable"
    else:state="unresolved"
    return {"id":r["_i"],"company":r["company"],"seeds":seeds,"status":state,"pages":pages,"career_pages":career_pages,"closed_signals":closed_signals,"jobs":jobs,"ats_links":boards,"errors":len(errs),"error_samples":errs[:10],"failure_kinds":dict(failures),"remaining_queued":len(q),"js_shells":js_shells,"at":now()}

async def main(args):
    rows=load_registry(Path(args.registry))
    store=Store(Path(args.output))
    latest={s["id"]:s for s in read_jsonl(store.out/"web-status.jsonl") if "id" in s}
    completed={i for i,s in latest.items() if s.get("status") in ("retrieved","ats_only","ats_discovered","excluded","missing_url","no_career_page_found")}
    tasks=[];skip=collections.Counter()
    for i,r in enumerate(rows):
        r["_i"]=i
        if i in completed:
            skip["resumed"]+=1;continue
        # Honor permanent denials on resume. Preserve previous status lines
        # (including before classification was introduced) for provenance.
        previous=latest.get(i,{})
        prev_errors=[e.get("error","") for e in previous.get("error_samples",[])]
        prev_kinds=set(previous.get("failure_kinds",{})) or {access_failure(s) for s in prev_errors}
        if previous.get("status") in ("network_denied","access_denied") or (prev_kinds&{"network_denied","access_denied"}):
            skip["prior_access_denial"]+=1;continue
        if args.retry_only and "transient" not in prev_kinds:
            skip["new_or_nontransient_deferred"]+=1;continue
        if r.get("scan_state")=="excluded_company" and not args.include_excluded:
            store.append("web-status.jsonl",{"id":i,"company":r["company"],"status":"excluded","pages":0,"jobs":0,"at":now()})
            skip["excluded"]+=1;continue
        links=split_urls(r.get("careers_urls"))
        known_boards=[u for u in links+split_urls(r.get("website")) if board(u)]
        official=[u for u in links if not external(u) and not board(u)]
        websites=[u for u in split_urls(r.get("website")) if not external(u) and not board(u)]
        # Known API sources covered by the ATS lane. Still traverse explicit
        # non-ATS careers URLs so hybrid/parallel sources aren't lost.
        for u in known_boards:store.board(r,u)
        # Homepage fallback helps when a linked custom careers path moved or
        # a second hiring portal exists. Don't probe a website unnecessarily
        # if the only verified source is already an ATS board.
        seeds=list(dict.fromkeys(official + websites if official else ([] if known_boards else websites)))
        if not seeds:
            state="ats_only" if known_boards else "missing_url"
            skip[state]+=1
            reason="no public employer website/careers seed; domain resolution needed" if state=="missing_url" else "employer ATS source delegated to ATS lane"
            store.append("web-status.jsonl",{"id":i,"company":r["company"],"status":state,"reason":reason,"pages":0,"career_pages":0,"jobs":0,"at":now()})
            continue
        tasks.append((r,seeds))
    tasks.sort(key=lambda t:(t[0].get("priority","9")[:1], not bool(t[0].get("careers_urls")), "Pune" not in t[0].get("priority",""), t[0].get("company","")))
    if args.max_companies:tasks=tasks[:args.max_companies]
    print("PLAN",json.dumps({"registry":len(rows),"generic_to_fetch":len(tasks),"skipped":dict(skip),"max_pages_per_company":args.max_pages}),flush=True)
    queue=asyncio.Queue()
    for x in tasks:queue.put_nowait(x)
    async with httpx.AsyncClient(timeout=httpx.Timeout(args.timeout,connect=min(5,args.timeout)),headers={"User-Agent":UA,"Accept":"text/html,application/xhtml+xml,*/*;q=0.8"},limits=httpx.Limits(max_connections=args.workers,max_keepalive_connections=20)) as hc:
        client=PublicClient(hc,args.workers,args.host_delay)
        # A previously refused host may appear under more than one employer alias.
        # Never switch transport or retry a recorded network denial.
        client.paused.update(host(r.get("url","")) for r in read_jsonl(store.out/"failed-pages.jsonl")
                             if access_failure(r.get("error","")) in ("network_denied","access_denied"))
        async def worker():
            while True:
                try:r,seeds=queue.get_nowait()
                except asyncio.QueueEmpty:return
                try:
                    status=await crawl(store,client,r,seeds,args.max_pages)
                except Exception as e:
                    status={"id":r["_i"],"company":r["company"],"status":"unresolved","pages":0,"jobs":0,"error":str(e)[:500],"at":now()}
                store.append("web-status.jsonl",status)
                store.counts["companies_attempted"]+=1
                store.counts["status_"+status["status"]]+=1
                if store.counts["companies_attempted"]%50==0:
                    print("PROGRESS",json.dumps(dict(store.counts)|{"requests":client.requests,"remaining":queue.qsize()}),flush=True)
                queue.task_done()
        await asyncio.gather(*(worker() for _ in range(args.workers)))
    print("FINAL",json.dumps(dict(store.counts)|{"registry":len(rows),"requests":client.requests}),flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--registry",default=os.getenv("JOBRADAR_REGISTRY","Startup-Registry-2026-12-17.tsv"))
    ap.add_argument("--output",default=os.getenv("JOBRADAR_OUTPUT","jobradar-full"))
    ap.add_argument("--workers",type=int,default=16)
    ap.add_argument("--host-delay",type=float,default=2)
    ap.add_argument("--timeout",type=float,default=8)
    ap.add_argument("--max-pages",type=int,default=80)
    ap.add_argument("--max-companies",type=int,default=0)
    ap.add_argument("--include-excluded",action=argparse.BooleanOptionalAction,default=True)
    ap.add_argument("--retry-only",action="store_true")
    asyncio.run(main(ap.parse_args()))
