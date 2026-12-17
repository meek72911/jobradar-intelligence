"""Read public career cards not exposed as JSON-LD or ATS feeds.
This returns evidence snippets for manual review, not verified jobs.
"""
import argparse, asyncio, csv, json, re, time
from pathlib import Path
from urllib.parse import urljoin,urlparse
from urllib.robotparser import RobotFileParser
import httpx
from lxml import html
from app.lib.eligibility import ROLE, BAD, JUNIOR, PROOF

def extract_cards(body, url):
    try: root = html.fromstring(body)
    except (ValueError, html.etree.ParserError): return []
    out=[];seen=set()
    for node in root.xpath('//h1|//h2|//h3|//h4|//h5|//a'):
        if any(a.tag in ("header","footer","nav") for a in node.iterancestors()):continue
        title=' '.join(node.text_content().split())
        if len(title)>110 or len(title)<4 or not ROLE.search(title) or BAD.search(title):continue
        if re.search(r'(?:our services|what we do|software development services|job alerts|careers? at|jobs? at|why join)',title,re.I):continue
        href = node.get('href')
        if href and re.search(r'/(?:services|products|solutions|blog|case-studies|industries)(?:/|$)',urljoin(url,href),re.I):continue
        if node.tag=='a' and not JUNIOR.search(title) and not re.search(r'/(?:jobs?|careers?|positions?|openings?)/',urljoin(url,href or ''),re.I):continue
        # Pick smallest ancestor with useful job-specific context; never treat whole careers page as a role.
        for parent in [node,*list(node.iterancestors())[:4]]:
            text=' '.join(parent.text_content().split())
            if len(text)>2500 or parent.tag in ('body','html','header','nav','footer'):break
            links=[(a.get('href'), ' '.join(a.text_content().split())) for a in parent.xpath('.//a[@href]')]
            if len(text)<50 and not href:continue
            if not JUNIOR.search(title) and not PROOF.search(text) and not re.search(r'0\s*[-–]\s*[12]\s*year|fresher|entry.level',text,re.I):continue
            if not re.search(r'apply|position|opening|experience|internship|location|remote|Pune|job type',text,re.I) and not href:continue
            candidates=[urljoin(url,u) for u,t in links if u and re.search(r'apply|view (?:job|role|details)|read more|job |career',t,re.I)]
            if href and not href.startswith('#'):candidates.insert(0,urljoin(url,href))
            if (title.lower(),candidates[0] if candidates else url) in seen:break
            seen.add((title.lower(),candidates[0] if candidates else url))
            out.append({'title':title,'page':url,'links':list(dict.fromkeys(candidates))[:4],'evidence':text[:2500]})
            break
    return out

async def run(args):
    rows=list(csv.DictReader(args.registry.open(),delimiter='\t'))
    previous={x['company'].casefold() for x in csv.DictReader(args.exclude.open(),delimiter='\t')}
    sources=[]
    for line in (args.scan_dir/'web-status.jsonl').read_text().splitlines():
        x=json.loads(line);r=rows[x['id']]
        if x['status']!='career_page_retrieved' or not r['priority'].startswith('1') or x['company'].casefold() in previous:continue
        # Scan only actual career URLs, not company homepages or social platforms.
        if not re.search(r'career|jobs|hiring|openroles|vacanc',x['url'],re.I):continue
        sources.append(x)
    sources.sort(key=lambda x:(not rows[x['id']]['priority'].startswith('1-Pune'),x['company'].casefold()))
    sem=asyncio.Semaphore(20);locks={};done=0;count=0
    output=args.scan_dir/'career-card-results.jsonl'
    processed=set()
    if output.exists():
        processed={json.loads(l)['id'] for l in output.read_text().splitlines()}
    sources=[x for x in sources if x['id'] not in processed][:args.limit]
    async with httpx.AsyncClient(timeout=8,headers={'User-Agent':'JobRadar/1.0 (public career-page research)'},limits=httpx.Limits(max_connections=20)) as c:
        async def task(x):
            nonlocal done,count
            url=x['url'];host=urlparse(url).hostname
            async with sem,locks.setdefault(host,asyncio.Lock()):
                result={'id':x['id'],'company':x['company'],'url':url,'cards':[]}
                try:
                    p=urlparse(url)
                    if p.scheme not in ('http','https') or not host or '.' not in host or p.username or p.password or p.port not in (None,80,443):raise ValueError('invalid URL')
                    robots=await c.get(f'{p.scheme}://{p.netloc}/robots.txt',follow_redirects=False)
                    if robots.status_code not in (200,404,410):raise ValueError(f'robots HTTP {robots.status_code}')
                    rp=RobotFileParser();rp.parse(robots.text.splitlines() if robots.status_code==200 else [])
                    if not rp.can_fetch('JobRadar',url) or (rp.crawl_delay('*') or rp.crawl_delay('JobRadar') or 0)>2:raise ValueError('robots restrictions')
                    await asyncio.sleep(2)
                    response=await c.get(url,follow_redirects=False);response.raise_for_status()
                    result['cards']=extract_cards(response.text[:2_000_000],url)
                    result['status']='ok'
                except Exception as e:result['status']='unresolved';result['error']=str(e)[:160]
                with output.open('a') as f:f.write(json.dumps(result,ensure_ascii=False)+'\n')
                done+=1;count+=len(result['cards'])
                if done%20==0:print(f'CARD_SCAN {done}/{len(sources)} pages, {count} candidate cards',flush=True)
        await asyncio.gather(*(task(x) for x in sources))
    print(f'CARD_SCAN DONE {done} pages, {count} candidate cards',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--registry',required=True,type=Path);p.add_argument('--scan-dir',required=True,type=Path);p.add_argument('--exclude',required=True,type=Path);p.add_argument('--limit',type=int,default=150)
    asyncio.run(run(p.parse_args()))
