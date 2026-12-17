"""Read-only local runner over existing registry; uses JobRadar providers/normalizer.
No db credentials, applications, email, bypasses, or writes to remote services."""
import asyncio,csv,json,re,os,time,collections,html,sys,ipaddress
from urllib.parse import urlparse,urljoin
from urllib.robotparser import RobotFileParser
from html.parser import HTMLParser
from pathlib import Path
import httpx
from app.acquisition.providers import ATSProvider,HttpProvider,extract_ld_jobpostings
from app.acquisition.normalize import normalize_job
from app.lib.canonical import detect_ats
from app.acquisition.canonical_url import normalize
REG=os.environ.get('JOBRADAR_REGISTRY','Startup-Registry-2026-12-17.tsv')
OUT=Path(os.environ.get('JOBRADAR_OUTPUT','jobradar-bulk'));OUT.mkdir(exist_ok=True)
rows=list(csv.DictReader(open(REG),delimiter='\t'))
def safe(u):
 try:
  p=urlparse(u); h=p.hostname or ''
  if p.scheme not in ('https','http') or not h or p.username or p.password or p.port not in (None,443,80) or '.' not in h or h.endswith(('.local','.internal')):return False
  try:return ipaddress.ip_address(h).is_global
  except ValueError:return True
 except ValueError:return False
def external(u):
 h=(urlparse(u).hostname or '').lower()
 return any(h==x or h.endswith('.'+x) for x in ['ycombinator.com','wellfound.com','linkedin.com','indeed.com','producthunt.com','crunchbase.com','glassdoor.com','naukri.com','github.com','facebook.com','instagram.com','twitter.com','x.com','notion.site','notion.so','docs.google.com','forms.gle','tally.so','typeform.com','google.com'])
def board(u):
 if not safe(u):return None
 p=urlparse(u); h=(p.hostname or '').lower()
 a=detect_ats(u);k=a['ats_type'];token= p.path.strip('/').split('/')[0]
 allowed={'greenhouse':{'boards.greenhouse.io','job-boards.greenhouse.io'},'lever':{'jobs.lever.co'},'ashby':{'jobs.ashbyhq.com'}}
 return (k,token) if h in allowed.get(k,set()) and re.fullmatch(r'[\w.-]+',token or '') else None
ats={}; generic=[]; excluded=[]; missing=[]
for i,r in enumerate(rows):
 r['_i']=i
 if r['scan_state']=='excluded_company':excluded.append(r);continue
 links=[u.strip() for u in r['careers_urls'].split(' | ') if safe(u.strip())]
 bs=[(board(u),u) for u in links if board(u)]
 if bs:
  for (k,t),u in bs:
   key=(k,t.lower());ats.setdefault(key,{'kind':k,'token':t,'url':u,'companies':[]})
   if i not in [x['_i'] for x in ats[key]['companies']]:ats[key]['companies'].append(r)
  continue
 candidates=[u for u in links if not external(u)]
 u=candidates[0] if candidates else next((v.strip() for v in r['website'].split(' | ') if safe(v.strip()) and not external(v.strip())), '')
 if safe(u) and not external(u):generic.append((r,u,bool(candidates)))
 else:missing.append(r)
generic.sort(key=lambda t: (not t[0]['priority'].startswith('1'), not t[2], t[0]['scan_state']=='attempt_unresolved', not bool(re.search(r'\b(?:saas|software|ai|webflow|devtools|developer tools|edtech)\b',t[0]['notes'],re.I)), t[0]['company'].casefold()))
if os.environ.get('JOBRADAR_PUNE_ONLY')=='1':
 generic=[t for t in generic if t[0]['priority'].startswith('1-Pune')]
print('PLAN',len(rows),'excluded',len(excluded),'missing/aggregator only',len(missing),'ATS boards',len(ats),'ATS company records',len(set(c['_i'] for x in ats.values() for c in x['companies'])),'generic',len(generic),flush=True)
# Plan written before network activity.
with open(OUT/'plan.json','w') as f:json.dump({'total':len(rows),'excluded':len(excluded),'missing':len(missing),'ats_boards':len(ats),'ats_companies':len(set(c['_i'] for x in ats.values() for c in x['companies'])),'generic':len(generic)},f)
with open(OUT/'excluded_missing.tsv','w') as f:
 w=csv.writer(f,delimiter='\t');w.writerow(['company','reason'])
 for r in excluded:w.writerow([r['company'],'previously excluded'])
 for r in missing:w.writerow([r['company'],'no verified direct URL'])
def append(path,rec):
 with open(OUT/path,'a',encoding='utf8') as f:f.write(json.dumps(rec,ensure_ascii=False,default=str)+'\n')
def prev(path,field):
 pp=OUT/path
 if not pp.exists():return set()
 return {json.loads(line).get(field) for line in pp.read_text().splitlines() if line.strip()}
doneats=prev('ats-status.jsonl','key');doneweb=prev('web-status.jsonl','id')
counts=collections.Counter()
START=time.monotonic()
class Page(HTMLParser):
 def __init__(self):super().__init__();self.links=[];self.a=None;self.parts=[];self.h1=[];self.inh=False;self.text=[];self.skip=0
 def handle_starttag(self,tag,attrs):
  if tag=='a':self.a=dict(attrs).get('href','');self.parts=[]
  if tag=='h1':self.inh=True
  if tag in ('script','style','noscript','svg','header','footer','nav'):self.skip+=1
 def handle_data(self,d):
  if not self.skip and d.strip():self.text.append(d.strip())
  if self.a is not None:self.parts.append(d)
  if self.inh:self.h1.append(d)
 def handle_endtag(self,tag):
  if tag=='a' and self.a is not None:self.links.append((self.a,' '.join(self.parts).strip()));self.a=None
  if tag=='h1':self.inh=False
  if tag in ('script','style','noscript','svg','header','footer','nav') and self.skip:self.skip-=1
TITLE=re.compile(r'\b(engineer|development|developer|design(?:er)?|qa|quality assurance|test(?:er|ing)?|frontend|front.end|back.end|full.stack|android|ios|software|automation)\b',re.I)
JUNIOR=re.compile(r'\b(intern(?:ship)?|junior|fresher|trainee|associate|new grad|graduate|entry.level|engineer i|developer i)\b',re.I)
SENIOR=re.compile(r'\b(senior|sr\.?|staff|principal|lead|head|manager|director|architect|vice president|sales|marketing|recruiter|hardware|mechanical|civil|automotive)\b',re.I)
def record(company,kind,raw,url):
 try:
  j=normalize_job({'company_name':company,'url':url},origin={'kind':kind,'payload':raw,'source_url':url})['job']
  if kind=='greenhouse':j['date_posted']=raw.get('first_published') # updated_at is not original publication
  if kind=='ashby':j['date_posted']=raw.get('publishedAt') or raw.get('postedAt');j['date_status']='published date may reflect republishing'
  if kind=='lever':j['description']=html.unescape(j.get('description') or '')+' '+' '.join(html.unescape(str(q.get('text',''))) +' '+html.unescape(str(q.get('content',''))) for q in raw.get('lists',[]) if isinstance(q,dict))
  j['description']=re.sub(r'<[^>]+>',' ',html.unescape(j.get('description','') or ''))
  if kind=='ashby':
   if raw.get('applyUrl'):j['application_url']=raw['applyUrl']
   for loc in raw.get('secondaryLocations',[]):
    if isinstance(loc,dict) and loc.get('location'):j['locations'].append(loc['location'])
  if kind=='lever' and raw.get('applyUrl'):j['application_url']=raw['applyUrl']
  if kind=='html' and raw.get('application_url'):j['application_url']=raw['application_url']
  j['raw_workplace_type']=raw.get('workplaceType') or raw.get('workplace_type') or raw.get('isRemote')
  j['raw_compensation']=raw.get('compensation') or raw.get('salaryRange') or raw.get('baseSalary') or raw.get('salaryDescription')
  j['company_name']=company
  j['source_url']=url
  title=j.get('title','')
  if TITLE.search(title) and not SENIOR.search(title):
   # Keep non-senior technical jobs for offline filtering, not a match claim.
   append('technical-jobs.jsonl',j);counts['technical']+=1
  counts['raw']+=1
 except Exception as e:counts['normalize_errors']+=1
class LimitedClient:
 def __init__(self,c):
  self.c=c;self.global_sem=asyncio.Semaphore(24);self.locks={};self.last={};self.blocked_hosts=set()
 async def get(self,url,**kwargs):return await self.req('GET',url,**kwargs)
 async def post(self,url,**kwargs):return await self.req('POST',url,**kwargs)
 async def req(self,method,url,**kwargs):
  if not safe(url):raise ValueError('unsafe URL')
  redirects=kwargs.pop('follow_redirects',False)
  # No redirect across unsafe/unrelated destinations; only follow public web redirects.
  kwargs['timeout']=min(float(kwargs.get('timeout',12)),12)
  for _ in range(4):
   host=urlparse(url).hostname.lower()
   if host in self.blocked_hosts:raise RuntimeError('host paused due to rate limit')
   lock=self.locks.setdefault(host,asyncio.Lock())
   async with lock:
    wait=2-(time.monotonic()-self.last.get(host,0))
    if wait>0:await asyncio.sleep(wait)
    self.last[host]=time.monotonic()
    async with self.global_sem:
     r=await self.c.request(method,url,follow_redirects=False,**kwargs)
    if r.status_code==429:self.blocked_hosts.add(host)
   if redirects and r.is_redirect and r.headers.get('location'):
    url=urljoin(url,r.headers['location'])
    if not safe(url):raise ValueError('unsafe redirect')
    continue
   return r
  raise RuntimeError('too many redirects')
async def do_ats(lc,x):
 key=x['kind']+':'+x['token'].lower()
 if key in doneats:return
 co=x['companies'][0]['company']
 res=await ATSProvider().fetch(x['url'],client=lc,ats_type=x['kind'],board=x['token'])
 data=res.get('structured_data',[])
 for item in data:record(co,x['kind'],item.get('raw',{}),item.get('url') or x['url'])
 append('ats-status.jsonl',{'key':key,'companies':[c['company'] for c in x['companies']],'ids':[c['_i'] for c in x['companies']],'status':res['status'],'jobs':len(data),'error':res.get('diagnostics',{}).get('error',''),'endpoint':res.get('final_url')})
 counts['ats_done']+=1;counts['ats_ok']+=res['status']=='ok'
async def do_web(lc,t):
 r,url,known=t;i=r['_i'];co=r['company']
 if i in doneweb:return
 state='unresolved';error='';n=0;requests=0
 try:
  p=urlparse(url);base=p.scheme+'://'+p.netloc
  robots=await lc.get(base+'/robots.txt',timeout=8,follow_redirects=True);requests+=1
  rp=RobotFileParser()
  if robots.status_code in (401,403,429):raise RuntimeError('robots unavailable/forbidden '+str(robots.status_code))
  if robots.status_code>=500:raise RuntimeError('robots server error '+str(robots.status_code))
  rp.parse(robots.text.splitlines() if robots.status_code==200 else [])
  if not rp.can_fetch('job-agent',url):raise RuntimeError('robots disallow')
  delay=rp.crawl_delay('*') or rp.crawl_delay('job-agent')
  if delay and delay>2:raise RuntimeError('crawl delay exceeds pilot budget')
  res=await HttpProvider().fetch(url,client=lc,timeout=8);requests+=1
  if res['status']!='ok':raise RuntimeError(res['diagnostics'].get('error','failed'))
  content=res['content'];final=res['final_url'];state='career_page_retrieved' if known else 'homepage_retrieved'
  if external(final):raise RuntimeError('redirect to directory/aggregator')
  pg=Page();pg.feed(content[:2_000_000])
  def ld(page,link):
   nonlocal n
   for entry in extract_ld_jobpostings(page):
    record(co,'jsonld',entry.get('raw',{}),link);n+=1
  ld(content,final)
  homehost=urlparse(final).hostname
  def allowed_url(u):return safe(u) and not external(u) and urlparse(u).hostname==homehost and rp.can_fetch('job-agent',u)
  # Employer linked ATS boards, not guessed board slugs.
  ats_links=[];career=[];detail=[]
  for href,txt in pg.links:
   u=urljoin(final,href);bt=board(u)
   if bt and bt not in [x[0] for x in ats_links]:ats_links.append((bt,u))
   if not allowed_url(u):continue
   if re.search(r'career|hiring|openings|jobs|join.our.team',txt+' '+urlparse(u).path,re.I) and u!=final and u not in career:career.append(u)
   if TITLE.search(txt) and JUNIOR.search(txt) and not SENIOR.search(txt) and re.search(r'career|job|position|opening|vacanc',urlparse(u).path,re.I) and u not in [x[0] for x in detail]:detail.append((u,txt))
  if not known and not career and not n and not ats_links:
   probe=urljoin(final,'/careers')
   if allowed_url(probe) and probe!=final:career.append(probe)
  if not n and not ats_links and not detail and career and not known:
   url2=career[0]
   rr=await HttpProvider().fetch(url2,client=lc,timeout=8);requests+=1
   if rr['status']=='ok':
    state='career_page_retrieved';ld(rr['content'],rr['final_url'])
    pg2=Page();pg2.feed(rr['content'][:2_000_000])
    for href,txt in pg2.links:
     u=urljoin(rr['final_url'],href);bt=board(u)
     if bt and bt not in [x[0] for x in ats_links]:ats_links.append((bt,u))
     if allowed_url(u) and TITLE.search(txt) and JUNIOR.search(txt) and not SENIOR.search(txt) and re.search(r'career|job|position|opening|vacanc',urlparse(u).path,re.I) and u not in [x[0] for x in detail]:detail.append((u,txt))
  for bt,u in ats_links[:1]:
   key=bt[0]+':'+bt[1].lower()
   if (bt[0],bt[1].lower()) not in ats:
    # Record new official board for next stage rather than overscheduling shared APIs.
    append('discovered-boards.jsonl',{'company':co,'key':key,'url':u,'id':i})
  # Also use existing role-detail URLs from registry, on same employer host.
  def role_url(u):
   return bool(re.search(r'/(?:careers?|jobs?|positions?|openings?|vacanc(?:y|ies))/(?!apply/?$)[^/?#]+',urlparse(u).path,re.I))
  for u in r['careers_urls'].split(' | '):
   if allowed_url(u) and role_url(u) and u not in [a for a,b in detail]:detail.append((u,''))
  def page_role(page,link,hint):
   h=' '.join(page.h1).strip()
   if not h or not TITLE.search(h) or SENIOR.search(h) or len(h)>160:return
   desc='\n'.join(page.text)
   if len(desc)<250 or not re.search(r'qualifications|requirements|responsibilities|what you.ll|what we.re looking|about the role|job description|what you will|skills required',desc,re.I):return
   if not re.search(r'apply(?: now| for| today)?|application',desc,re.I):return
   if re.search(r'no longer accepting applications|position (?:has been|is) filled|job is no longer available|applications (?:are|have) closed',desc,re.I):return
   # Extract explicit role header geography, never infer from company headquarters.
   header=' '.join(page.text[:35])
   loc=''
   if re.search(r'\bremote\b|work from home|\bwfh\b',header,re.I):
    if re.search(r'\bIndia\b',header,re.I):loc='Remote India'
    elif re.search(r'worldwide|anywhere in the world',header,re.I):loc='Remote worldwide'
    else:loc='Remote'
   elif re.search(r'\bPune\b',header,re.I):loc='Pune'
   record(co,'html',{'title':h,'description':desc,'locations':[loc] if loc else [],'url':link},link)
   return True
  if not n and known and role_url(final): 
   if page_role(pg,final,''):n+=1
  for u,txt in detail[:3]:
   append('html-leads.jsonl',{'company':co,'role':txt[:250],'url':u,'source':final,'status':'unverified role link'})
   if u==final:continue
   try:
    rr=await HttpProvider().fetch(u,client=lc,timeout=8);requests+=1
    if rr['status']!='ok' or not allowed_url(rr['final_url']):continue
    before=n;ld(rr['content'],rr['final_url'])
    if n==before:
     detail_page=Page();detail_page.feed(rr['content'][:2_000_000])
     if page_role(detail_page,rr['final_url'],txt):n+=1
   except Exception:continue
  if n:state='structured_jobs_retrieved'
  elif ats_links:state='ats_link_discovered'
  elif detail:state='role_links_discovered'
 except Exception as e:error=str(e)[:400];state='unresolved'
 append('web-status.jsonl',{'id':i,'company':co,'url':url,'status':state,'structured_jobs':n,'requests':requests,'error':error})
 counts['web_done']+=1;counts['web_ok']+=state!='unresolved'
async def main():
 async with httpx.AsyncClient(timeout=12,headers={'User-Agent':'JobRadar/1.0 (public career-page research)'},limits=httpx.Limits(max_connections=30,max_keepalive_connections=15)) as c:
  lc=LimitedClient(c)
  async def lane(items,fn,n):
   q=asyncio.Queue()
   for item in items:q.put_nowait(item)
   async def w():
    while not q.empty():
     try:item=q.get_nowait()
     except asyncio.QueueEmpty:return
     try:await fn(lc,item)
     finally:q.task_done()
   await asyncio.gather(*(w() for _ in range(n)))
  async def progress():
   while True:
    await asyncio.sleep(15);print('PROGRESS',round(time.monotonic()-START),'sec',dict(counts),flush=True)
  progress_task=asyncio.create_task(progress())
  try:await asyncio.gather(*(lane([x for x in ats.values() if x['kind']==k and x['kind']+':'+x['token'].lower() not in doneats][:int(os.environ.get('JOBRADAR_ATS_LIMIT','99999'))],do_ats,2) for k in ('greenhouse','lever','ashby')),lane([x for x in generic if x[0]['_i'] not in doneweb][:int(os.environ.get('JOBRADAR_WEB_LIMIT','99999'))],do_web,24))
  finally:progress_task.cancel()
 print('FINAL',dict(counts),flush=True)
if __name__=='__main__':asyncio.run(main())
