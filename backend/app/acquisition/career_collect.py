"""Passively discover public job URLs, ATS boards, and visible JDs.

No role/title eligibility filter. Caller must enforce robots, budgets, host
allow-lists and request throttles. Listing snippets are labeled incomplete.
"""
from __future__ import annotations
import json
import re
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit
from lxml import html as LH

ATS = ("greenhouse.io","lever.co","ashbyhq.com","workable.com","recruitee.com",
       "breezy.hr","jobvite.com","smartrecruiters.com","teamtailor.com","bamboohr.com",
       "jobs.personio.de","jobs.personio.com","myworkdayjobs.com","applytojob.com",
       "jazz.co","hirehive.com","homerun.co","pinpointhq.com","comeet.co","zohorecruit.com",
       "careers-page.com","factorialhr.com","join.com")
CAREER=re.compile(r"\b(?:careers?|jobs?|vacanc(?:y|ies)|hiring|open (?:roles|positions)|openings?|join (?:us|our team|the team)|work with us|work at)\b",re.I)
CAREER_PATH=re.compile(r"(?:^|/)(?:careers?|jobs?|positions?|openings?|vacanc(?:ies|y)|requisitions?|open[-_]roles|join[-_]us|join[-_]our[-_]team|work[-_]with[-_]us|hiring|employment)(?:/|$|\.html?$)",re.I)
ROLE_PATH=re.compile(r"(?:^|/)(?:careers?|jobs?|positions?|openings?|vacanc(?:ies|y)|requisitions?|job[-_]detail|role|roles|job[-_]posting|job[-_]opening|open[-_]roles)/[^/?#]+",re.I)
CONTEXT=re.compile(r"\b(?:responsibilit(?:y|ies)|qualifications?|requirements?|what (?:you(?:'|’)ll|you will|we(?:'|’)re looking for|we are looking for)|about (?:the|this) (?:role|job|position)|job description|skills required|who you are|what you bring|your mission|your impact|your role)\b",re.I)
CLOSED=re.compile(r"\b(?:not accepting applications|no longer accepting applications|this (?:job|position|role) (?:has been|is) (?:filled|closed|removed)|this (?:job|position|role) is no longer available|applications (?:are|have) closed)\b",re.I)
APPLY=re.compile(r"\b(?:apply(?:\s+(?:now|today|for this|for the))?|submit (?:an |your )?application|application form|send (?:your )?(?:cv|resume|résumé))\b",re.I)
GENERIC=re.compile(r"^(?:careers?|jobs?|openings?|vacanc(?:y|ies)|current openings?|job openings?|open positions?|open roles?|available positions?|available roles?|current vacancies|join (?:our team|us|the team)|work (?:with|at) us|(?:careers?|jobs?|openings?)\s+(?:at|in|with)\b.*|join our team.*|about (?:us|the role)|what we do|why join.*|what we offer|our benefits|job description|responsibilities|qualifications|requirements|apply now)$",re.I)
ASSET=re.compile(r"\.(?:js|css|png|jpe?g|svg|gif|webp|woff2?|ico|mp4|zip|pdf)(?:$|\?)",re.I)
BAD_PATH=re.compile(r"(?:^|/)(?:privacy|terms|cookies?|legal|faq|benefits|culture|about|blog|news|contact|login|sign[-_]?in|support|candidate[-_]?privacy|diversity|services|products|people|team)(?:/|$)",re.I)
# Category, product-persona and search pages are not job-detail URLs.
CATEGORY_PATH=re.compile(r"/(?:jobs?|careers?)/(?:role|search|dept|departments?|categor(?:y|ies)|teams?|functions?|locations?)(?:/|$)|/roles/for-|/solutions/|/for-[a-z-]+$",re.I)
PERSONA_ROLES=re.compile(r"/roles/[a-z0-9-]*s/?$",re.I)
PERSONA_KEEP=re.compile(r"(?:success|saas|ops|analytics|systems|devops|ms|hris)/?$",re.I)
CATEGORY=re.compile(r"^(?:engineering|design|product|sales|marketing|operations|customer[-_]success|finance|technology|business|hr|people|remote|india|europe|asia|internships?|graduate|all|departments?|locations?|search|openings?|apply|index|jobs?|careers?)$",re.I)
ATTRS=("href","src","data-href","data-url","data-src","data-job-url","data-apply-url")
ATS_LITERAL = re.compile(r"(?:(?:https?:)?//)(?:[A-Za-z0-9._%-]+\.)?(?:"+"|".join(re.escape(x) for x in ATS)+r")(?::\d+)?(?:/[^\s\x22\x27<>\\]*)?",re.I)
TRACKING={"utm_source","utm_medium","utm_campaign","utm_content","utm_term","utm_id","gclid","fbclid"}

def _ats(url):
    host=(urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host==s or host.endswith("."+s) for s in ATS)

def _url(value,base):
    if not isinstance(value,str) or not value.strip():return ""
    value=value.strip()
    if value.startswith(("#","javascript:","mailto:","tel:","data:")):return ""
    try:
        p=urlsplit(urljoin(base,value))
        if p.scheme not in ("http","https") or not p.hostname or p.username or p.password:return ""
        items=[(k,v) for k,vs in parse_qs(p.query,keep_blank_values=True).items() if k.lower() not in TRACKING for v in vs]
        return urlunsplit((p.scheme,p.netloc.lower(),p.path or "/",urlencode(items),""))
    except ValueError:return ""

def _text(node):
    if node is None:return ""
    return "\n".join(" ".join(t.split()) for t in node.itertext() if t.strip()).strip()

def _html_text(value):
    if not value:return ""
    try:return _text(LH.fragment_fromstring(str(value),create_parent="div"))
    except (ValueError,LH.etree.ParserError):return str(value)

def _walk_json(data):
    if isinstance(data,list):
        for item in data:yield from _walk_json(item)
    elif isinstance(data,dict):
        yield data
        for value in data.values():
            if isinstance(value,(list,dict)):yield from _walk_json(value)

def _types(obj):
    t=obj.get("@type",[])
    return [t] if isinstance(t,str) else t if isinstance(t,list) else []

def _locations(raw):
    ls=raw.get("jobLocation") or raw.get("location") or []
    if not isinstance(ls,list):ls=[ls]
    out=[]
    for loc in ls:
        if isinstance(loc,str):out.append(loc)
        elif isinstance(loc,dict):
            address=loc.get("address") or loc
            if isinstance(address,str):out.append(address)
            elif isinstance(address,dict):
                a=[address.get(k) for k in ("addressLocality","addressRegion","addressCountry")]
                out.append(", ".join(str(x.get("name") or x.get("@id") or "") if isinstance(x,dict) else str(x) for x in a if x) or str(loc.get("name") or ""))
    if raw.get("jobLocationType")=="TELECOMMUTE":
        permitted=raw.get("applicantLocationRequirements",[])
        if isinstance(permitted,dict):permitted=[permitted]
        if isinstance(permitted,list):out += ["Remote: "+str(v["name"]) for v in permitted if isinstance(v,dict) and v.get("name")]
        if not any(x.startswith("Remote") for x in out):out.append("Remote (location restrictions unknown)")
    return list(dict.fromkeys(v for v in out if v))

def _role_path(url):
    p=urlsplit(url)
    if ASSET.search(p.path) or BAD_PATH.search(p.path) or CATEGORY_PATH.search(p.path):return False
    if PERSONA_ROLES.search(p.path) and not PERSONA_KEEP.search(p.path):return False
    if any(k.lower() in {"gh_jid","jobid","job_id","requisitionid","postingid","positionid","jid","vacancyid"} for k in parse_qs(p.query)):return True
    return bool(ROLE_PATH.search(p.path) and not CATEGORY.fullmatch(p.path.rstrip("/").split("/")[-1]))

def _meaningful_title(value):
    return bool(value and 2<=len(value)<=220 and not GENERIC.fullmatch(value.strip()))

def _link_kind(url,text,here):
    if not url or url==here:return ""
    if _ats(url):return "ats_urls"
    p=urlsplit(url)
    if ASSET.search(p.path) or BAD_PATH.search(p.path):return ""
    if _role_path(url):return "role_urls"
    if CAREER_PATH.search(p.path) or CAREER.search(text):return "career_urls"
    return ""

def _html_metadata(node):
    dates=node.xpath(".//*[@itemprop='datePosted']/@content|.//*[@itemprop='datePosted']/@datetime|.//time[@itemprop='datePosted']/@datetime")
    date = dates[0] if dates else None
    if not date:
        elems=node.xpath(".//*[@itemprop='datePosted']")
        if elems:date=" ".join(_text(elems[0]).split()) or None
    locations=[]
    for item in node.xpath(".//*[@itemprop='jobLocation']"):
        value=item.get("content") or " ".join(_text(item).split())
        if value and value not in locations:locations.append(value)
    return locations,date

def _apply_url(node,base):
    for a in node.xpath(".//a[@href]"):
        if APPLY.search(" ".join(_text(a).split())) or re.search(r"(?:^|/)(?:apply|application)(?:/|$|\?)",a.get("href",""),re.I):
            v=_url(a.get("href"),base)
            if v:return v
    return ""

def extract_career_page(body:str,url:str)->dict:
    """Return career_urls, role_urls, ats_urls, next_urls, jobs and page_kind.

    Jobs expose kind=jsonld/html, raw, common fields, description_complete and
    description_status. No JD truncation. HTML completeness is heuristic.
    """
    out={k:[] for k in ("career_urls","role_urls","ats_urls","next_urls","jobs")}
    out.update(page_kind="unknown",closed_signal=False,js_shell=False)
    if not body:return out
    here=_url(url,url)
    def add(key,value):
        if value and value not in out[key]:out[key].append(value)
    try:root=LH.fromstring(body)
    except (ValueError,LH.etree.ParserError):return out
    script_shell=bool(root.xpath("//script[@src] | //*[@id='root' or @id='app' or @id='__next']"))
    seen_jobs=set()
    for script in root.xpath("//script"):
        source=script.text or ""
        if "ld+json" in (script.get("type") or "").lower():
            try:data=json.loads(source)
            except (ValueError,TypeError):continue
            for raw in _walk_json(data):
                if not any(str(t).rsplit("/",1)[-1]=="JobPosting" for t in _types(raw)):continue
                title=str(raw.get("title") or raw.get("name") or "").strip()
                if not title:continue
                main_entity=raw.get("mainEntityOfPage")
                if isinstance(main_entity,dict):main_entity=main_entity.get("@id") or main_entity.get("url")
                role_url=_url(raw.get("url") or main_entity,url) or here
                description=_html_text(raw.get("description"))
                identifier=raw.get("identifier")
                sid=(identifier.get("value") or identifier.get("name")) if isinstance(identifier,dict) else identifier
                key=(role_url,title,str(sid or ""))
                if key in seen_jobs:continue
                seen_jobs.add(key)
                apply_url=_url(raw.get("applicationUrl") or raw.get("applyUrl"),url)
                out["jobs"].append({"kind":"jsonld","raw":raw,"title":title,"description":description,
                    "url":role_url,"application_url":apply_url or role_url,"locations":_locations(raw),
                    "date_posted":raw.get("datePosted"),"source_job_id":sid,
                    "description_complete":bool(description),"description_status":"published_jsonld" if description else "missing",
                    "closed_signal":bool(CLOSED.search(description))})
                if role_url!=here:add("role_urls",role_url)
        else:
            # Explicit public ATS URL literals in embedded scripts, not guessed APIs.
            source=source.replace("\\/", "/")
            for m in ATS_LITERAL.finditer(source):add("ats_urls",_url(m.group(),url))
    for node in root.iter():
        if not isinstance(node.tag,str):continue
        text=" ".join(_text(node).split()) if node.tag in ("a","button") else ""
        rel=node.get("rel","").lower().split()
        for attr in ATTRS:
            dest=_url(node.get(attr),url)
            if not dest:continue
            if "next" in rel or (node.tag=="a" and re.fullmatch(r"(?:next|next page|more jobs|load more|›|»|→)",text,re.I)):
                if CAREER_PATH.search(urlsplit(dest).path) or CAREER_PATH.search(urlsplit(here).path):add("next_urls",dest)
            kind=_link_kind(dest,text,here)
            if kind:add(kind,dest)
    # Remove navigation after preserving its career links.
    for node in root.xpath("//script|//style|//noscript|//svg|//nav|//header|//footer|//template"):
        if node.getparent() is not None:node.drop_tree()
    scope_list=root.xpath("//*[self::main or self::article or @role='main']")
    main_text=max((_text(n) for n in scope_list),key=len,default=_text(root))
    out["closed_signal"]=bool(CLOSED.search(main_text))
    headings=root.xpath("//h1")
    title=" ".join(_text(headings[0]).split()) if len(headings)==1 else ""
    if not out["jobs"] and _meaningful_title(title) and CONTEXT.search(main_text) and (
       _role_path(here) or (APPLY.search(main_text) and len(main_text)>180)
    ) and not out["closed_signal"]:
        if len(out["role_urls"])<2 or _role_path(here):
            locations,date_posted=_html_metadata(root)
            r={"title":title,"description":main_text,"url":here,"application_url":_apply_url(root,url) or here,
               "locations":locations,"date_posted":date_posted}
            out["jobs"].append(dict(r,kind="html",raw=dict(r),description_complete=True,
                                    description_status="role_page_text",closed_signal=False))
            out["page_kind"]="role_detail"
    if out["page_kind"]!="role_detail" and not out["jobs"]:
        cards=set()
        for h in root.xpath("//h2|//h3|//h4|//h5|//*[@itemprop='title']"):
            ht=" ".join(_text(h).split())
            if not _meaningful_title(ht) or CONTEXT.fullmatch(ht) or APPLY.fullmatch(ht):continue
            for anc in h.iterancestors():
                if anc.tag in ("main","body","html"):break
                candidate_text=_text(anc)
                # Avoid taking a container with unrelated titles.
                if any(x is not h and _meaningful_title(" ".join(_text(x).split())) for x in anc.xpath(".//"+h.tag)):break
                apply_url=_apply_url(anc,url)
                links=[]
                for a in anc.xpath(".//a[@href]"):
                    link=_url(a.get("href"),url)
                    if link and _link_kind(link,_text(a),here) in ("role_urls","ats_urls"):links.append(link)
                jobish=bool(CONTEXT.search(candidate_text))
                class_job=bool(re.search(r"(?:^|[\s_-])(?:job|vacancy|position|opening|role)(?:[\s_-]|$)",(anc.get("class") or "")+" "+(anc.get("id") or ""),re.I))
                if class_job and not links:
                    for a in h.xpath(".//a[@href]|./ancestor::a[@href]"):
                        link=_url(a.get("href"),url)
                        if link and link!=here and not BAD_PATH.search(urlsplit(link).path):
                            links.append(link)
                if not (apply_url or links or (class_job and jobish)):continue
                target=next((x for x in links if x!=apply_url),"") or here
                if target!=here:add("role_urls",target)
                key=(ht.casefold(),target)
                if key in cards:break
                cards.add(key)
                full=bool(jobish and len(candidate_text)>160)
                locations,date_posted=_html_metadata(anc)
                r={"title":ht,"description":candidate_text,"url":target,"application_url":apply_url or target,
                   "locations":locations,"date_posted":date_posted}
                out["jobs"].append(dict(r,kind="html",raw=dict(r),description_complete=full,
                                        description_status="inline_role_text" if full else "listing_only",
                                        closed_signal=bool(CLOSED.search(candidate_text))))
                break
    if out["page_kind"]=="unknown":
        if len(out["jobs"])==1 and out["jobs"][0]["kind"]=="jsonld" and out["jobs"][0]["url"]==here:out["page_kind"]="role_detail"
        elif out["jobs"] or out["role_urls"] or out["ats_urls"] or CAREER_PATH.search(urlsplit(here).path):out["page_kind"]="career_listing"
        elif out["career_urls"]:out["page_kind"]="site_with_careers"
    out["js_shell"]=bool(script_shell and len(main_text)<400 and not out["jobs"] and not out["role_urls"] and not out["ats_urls"])
    return out
