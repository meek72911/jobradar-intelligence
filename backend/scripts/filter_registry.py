"""Read-only offline screening of scanner output. No applications or DB writes."""
import argparse,csv,json,re,collections
from pathlib import Path
from datetime import date
from app.lib.eligibility import screen, clean

def key(s):return re.sub(r'[^a-z0-9]','',str(s or '').lower())
def read_jsonl(path):
    if not path.exists():return
    for line in path.read_text().splitlines():
        try:yield json.loads(line)
        except json.JSONDecodeError:continue
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--registry',required=True,type=Path)
    p.add_argument('--scan-dir',required=True,type=Path)
    p.add_argument('--exclude',action='append',default=[],type=Path,help='TSV with company names already contacted/applied')
    p.add_argument('--today',default=date.today().isoformat())
    args=p.parse_args()
    registry=list(csv.DictReader(args.registry.open(),delimiter='\t'))
    excluded=set(); sizes={}
    for r in registry:
        k=key(r['company'])
        if r['scan_state']=='excluded_company':excluded.add(k)
        m=re.search(r'\b(?:team\s*=\s*(\d+)|(\d+)\s+staff)\b',r.get('notes',''),re.I)
        if m:sizes[k]=int(m.group(1) or m.group(2))
    for f in args.exclude:
        for r in csv.DictReader(f.open(),delimiter='\t'):
            excluded.add(key(r.get('company') or r.get('Company')))
    seen=set();reasons=collections.Counter();rows=[]
    today=date.fromisoformat(args.today)
    for j in read_jsonl(args.scan_dir/'technical-jobs.jsonl'):
        co=key(j['company_name']);url=j.get('application_url') or j.get('canonical_url')
        jid=j.get('source_job_id') or (j.get('canonical_url') or url, key(j.get('title')), tuple(j.get('locations') or []))
        unique=(co,jid)
        if unique in seen:continue
        seen.add(unique)
        if co in excluded:reasons['excluded/already contacted company']+=1;continue
        if not url:reasons['no role URL']+=1;continue
        verdict=screen(j,employer_size=sizes.get(co))
        reasons[verdict['reason'] if verdict['tier']=='reject' else verdict['tier']]+=1
        if verdict['tier']=='reject':continue
        ds=clean(j.get('date_posted'))[:10]
        try: age=(today-date.fromisoformat(ds)).days
        except ValueError:age=None
        freshness='unknown' if age is None else 'older' if age>7 else 'fresh' if age>=0 else 'future/invalid'
        if j.get('source')=='ashby' and ds:freshness+='; publication may be repost'
        score=verdict['score']+(10 if freshness=='fresh' else 0)
        rows.append({'tier':verdict['tier'],'score':score,'company':j['company_name'],'role':j['title'],'geo':verdict['geo'],'date':ds,'freshness':freshness,'pay':json.dumps(j.get('raw_compensation'),ensure_ascii=False) if j.get('raw_compensation') else 'Undisclosed','size':sizes.get(co),'reason':verdict['reason'],'url':url,'role_url':j.get('canonical_url'),'description':clean(j.get('description'))})
    rows.sort(key=lambda r:(r['tier']!='review',-r['score'],r['company']))
    fields=['tier','score','company','role','geo','date','freshness','pay','size','reason','url','role_url','description']
    with (args.scan_dir/'screened-v2.tsv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=fields,delimiter='\t');w.writeheader();w.writerows(rows)
    print(json.dumps({'registry_rows':len(registry),'unique_technical_jobs':len(seen),'screened_candidates':len(rows),'outcomes':reasons},ensure_ascii=False,indent=2))
    for r in rows:print(*[r[k] for k in ('tier','company','role','geo','freshness','reason','url')],sep=' | ')
if __name__=='__main__':main()
