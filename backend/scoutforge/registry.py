"""ScoutForge X registry collection: collect first, export full JDs, review separately.

No model/API key, candidate scoring, email, forms, or application actions.
The source journals are the evidence; the export is a compact review input.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path

from . import registry_ats, registry_web
from .registry_input import load_registry, split_source_urls


JOURNALS=("ats-status.jsonl","web-status.jsonl","web-jobs.jsonl","ats-jobs.jsonl","manual-jobs.jsonl","discovered-boards.jsonl","failed-pages.jsonl")

def repair_tail(path: Path):
    """Recover only a final interrupted line; preserve the original fragment."""
    if not path.exists() or not path.stat().st_size:
        return
    with path.open("r+b") as f:
        f.seek(-1,2)
        if f.read(1)==b"\n":
            return
        end=f.tell()
        pos=end
        tail=b""
        while pos:
            n=min(65536,pos);pos-=n
            f.seek(pos)
            block=f.read(n)
            if b"\n" in block:
                idx=block.rfind(b"\n")
                pos+=idx+1
                tail=block[idx+1:]+tail
                break
            tail=block+tail
        try:
            json.loads(tail)
        except (ValueError,UnicodeError):
            with path.with_name(path.name+".interrupted").open("ab") as backup:
                backup.write(tail+b"\n")
            f.seek(pos);f.truncate()
        else:
            f.seek(0,2);f.write(b"\n")


def prepare(registry: Path, out: Path, *, allow_append: bool = False):
    rows = load_registry(registry)
    data = registry.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    path = out / "registry-manifest.json"
    if path.exists():
        prior = json.loads(path.read_text())
        if prior.get("sha256") != digest:
            size = prior.get("size_bytes")
            # Appending new rows is safe only if the previous bytes match
            # exactly and the old file ended at a record boundary. Existing
            # row IDs and source journals are then still attributable.
            if not (allow_append and isinstance(size, int) and 0 < size < len(data)
                    and data[size - 1:size] == b"\n" and len(rows) > prior.get("rows", len(rows))
                    and hashlib.sha256(data[:size]).hexdigest() == prior.get("sha256")):
                raise ValueError("Registry changed; use a new output directory (row IDs must stay stable); --allow-append accepts only unchanged-prefix additions")
            prior["previous_rows"] = prior["rows"]
        prior.update(sha256=digest, rows=len(rows), size_bytes=len(data))
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(prior, indent=2), encoding="utf-8")
        tmp.replace(path)
    elif any((out / n).exists() for n in JOURNALS):
        raise ValueError("Existing journal lacks a registry manifest. Export it with --phase export or use a new output directory.")
    else:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"sha256": digest, "rows": len(rows), "size_bytes": len(data), "created_at": registry_web.now()}, indent=2), encoding="utf-8")
        tmp.replace(path)
    for name in JOURNALS:
        repair_tail(out/name)
    return rows


def records(path: Path):
    """Yield intact records, tolerate only an interrupted trailing write."""
    if not path.exists():
        return
    with path.open(encoding="utf-8") as f:
        pending = f.readline()
        line_no = 0
        while pending:
            following = f.readline()
            line_no += 1
            try:
                data = json.loads(pending)
            except json.JSONDecodeError:
                if following or pending.endswith("\n"):
                    raise ValueError(f"Corrupt JSONL record: {path}:{line_no}")
                break
            if not isinstance(data, dict):
                raise ValueError(f"Expected object: {path}:{line_no}")
            yield line_no, data
            pending = following


def identity(j, lane, line):
    if lane == "ats":
        board = j.get("board_key")
        key = j.get("source_job_id") or j.get("canonical_url")
        if board and key:
            return json.dumps([lane, board, str(key)])
    elif j.get("record_key"):
        return json.dumps([lane, j["record_key"]])
    return json.dumps([lane, line])


def import_manual_evidence(path: Path, registry: Path, out: Path):
    """Append supplied, externally observed employer evidence, never fetch it.

    The importer binds exact company names to stable registry row IDs and
    preserves the original supplied record. It does not attest that a URL
    belongs to an employer, that a description is complete, or that a role is
    live. Missing explicit completeness is always partial/unknown.
    """
    rows = load_registry(registry)
    name_index = collections.defaultdict(list)
    for i, row in enumerate(rows):
        name_index[" ".join(row["company"].casefold().split())].append(i)
    journal = out / "manual-jobs.jsonl"
    previous = {j.get("evidence_digest") for _, j in records(journal)}
    accepted = []
    for line, raw in records(path):
        company = str(raw.get("company_name") or raw.get("company") or "").strip()
        ids = name_index.get(" ".join(company.casefold().split()), [])
        given_id = raw.get("registry_id")
        if given_id is not None:
            ids = [i for i in ids if i == given_id]
        if len(ids) != 1:
            raise ValueError(f"Manual evidence {path}:{line}: company must match exactly one registry row")
        title = str(raw.get("title") or raw.get("role") or "").strip()
        source = raw.get("source_url") or raw.get("official_url") or raw.get("canonical_url") or raw.get("url") or ""
        role = raw.get("official_url") or raw.get("canonical_url") or raw.get("url") or source
        apply = raw.get("application_url") or raw.get("apply_url") or role
        if not title or any(len(split_source_urls(str(u))) != 1 for u in (source, role, apply)):
            raise ValueError(f"Manual evidence {path}:{line}: title and public HTTP(S) source, role and application URLs required")
        source, role, apply = (split_source_urls(str(u))[0] for u in (source, role, apply))
        if any(not registry_web.safe(u) or registry_web.external(u) for u in (source, role)):
            raise ValueError(f"Manual evidence {path}:{line}: unsafe or third-party discovery source; supply employer/ATS URL")
        if not registry_web.safe(apply) or registry_web.external(apply):
            raise ValueError(f"Manual evidence {path}:{line}: unsafe or third-party application URL")
        description = raw.get("description") or raw.get("jd") or raw.get("job_description") or ""
        if not isinstance(description, str):
            raise ValueError(f"Manual evidence {path}:{line}: description must be text")
        # Only an explicit boolean `true`, without a partial/summary marker,
        # can identify the supplied capture as full; no inference by length.
        status = str(raw.get("description_status") or raw.get("completeness") or raw.get("jd_status") or "").casefold()
        complete = (raw.get("description_complete") is True and bool(description)
                    and not any(x in status for x in ("partial", "summary", "snippet", "unknown", "missing")))
        location = raw.get("locations") or raw.get("location") or []
        if isinstance(location, str):
            location = [location]
        if not isinstance(location, list):
            location = []
        sid = raw.get("source_job_id") or raw.get("job_id")
        rkey = hashlib.sha256(json.dumps([ids[0], str(sid or role), title.casefold()]).encode()).hexdigest()
        digest = hashlib.sha256(json.dumps([ids[0], raw], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if digest in previous:
            continue
        previous.add(digest)
        posted = raw.get("date_posted") or raw.get("original_date")
        record = {k: v for k, v in raw.items() if k != "raw"}
        record.update(company_name=rows[ids[0]]["company"], registry_id=ids[0], title=title,
                      source_url=source, canonical_url=role, application_url=apply,
                      description=description, description_complete=complete,
                      description_status="manual capture supplied as full (not independently verified)" if complete else ("manual partial/unknown completeness" if description else "missing"),
                      jd_status="retrieved" if complete else ("partial" if description else "missing"),
                      locations=location, date_posted=posted,
                      date_status=raw.get("date_status") or ("manual supplied date; see source evidence" if posted else "undated"),
                      retrieved_at=raw.get("retrieved_at") or raw.get("checked_on"),
                      imported_at=registry_web.now(), source="manual_evidence", record_key=rkey,
                      evidence_digest=digest, raw=raw)
        accepted.append(record)
    # Validate the whole input before writing any rows from it.
    if accepted:
        registry_ats.append(journal, accepted)
    return len(accepted)


def quality(j, lane):
    if not j.get("description"):
        return 0
    if j.get("description_complete") is False or j.get("jd_status") == "partial":
        return 1
    if lane == "ats" or j.get("description_complete") is True:
        return 3
    return 2  # older journal, completeness unknown


def export(out: Path, registry: Path):
    """Deduplicate by source requisition only. Raw journals retain all variants."""
    rows = load_registry(registry)
    out.mkdir(parents=True, exist_ok=True)
    manifest=out/"registry-manifest.json"
    if manifest.exists() and json.loads(manifest.read_text()).get("sha256") != hashlib.sha256(registry.read_bytes()).hexdigest():
        raise ValueError("Registry changed; cannot attribute existing journal rows to it")
    counts = collections.Counter()
    statuses = collections.Counter()
    with tempfile.TemporaryDirectory(dir=out) as workspace:
        db = sqlite3.connect(Path(workspace) / "export.db")
        try:
            db.execute("CREATE TABLE jobs (k TEXT PRIMARY KEY, quality INTEGER, observed TEXT, body TEXT)")
            for lane in ("web", "ats", "manual"):
                name = f"{lane}-jobs.jsonl"
                for line, j in records(out / name):
                    counts[lane] += 1
                    key = identity(j, lane, line)
                    q = quality(j, lane)
                    row = {k: v for k, v in j.items() if k != "raw"}
                    row["description_status"] = row.get("description_status") or {0:"missing", 1:"partial", 2:"unknown completeness", 3:"source description retrieved"}[q]
                    row["source_record"] = {"file": name, "line": line}
                    row["source_identity"] = key
                    db.execute(
                        "INSERT INTO jobs VALUES (?,?,?,?) ON CONFLICT(k) DO UPDATE SET quality=excluded.quality,observed=excluded.observed,body=excluded.body "
                        "WHERE excluded.quality>jobs.quality OR (excluded.quality=jobs.quality AND excluded.observed>=jobs.observed)",
                        (key, q, str(j.get("retrieved_at") or ""), json.dumps(row, ensure_ascii=False)),
                    )
            db.commit()
            temp=out/"all-jobs.jsonl.tmp"
            with temp.open("w",encoding="utf-8") as f:
                for q, body in db.execute("SELECT quality,body FROM jobs ORDER BY k"):
                    statuses[{0:"missing",1:"partial",2:"unknown",3:"source_description_retrieved"}[q]]+=1
                    f.write(body+"\n")
            temp.replace(out/"all-jobs.jsonl")
        finally:
            db.close()

    web={r["id"]:r for _,r in records(out/"web-status.jsonl") if isinstance(r.get("id"),int)}
    ats={r["key"]:r for _,r in records(out/"ats-status.jsonl") if r.get("key")}
    web_attempt={i for i,r in web.items() if r.get("status") not in {"ats_only","excluded","missing_url"}}
    ats_attempt={i for r in ats.values() for i in r.get("ids",[]) if isinstance(i,int)}
    manual_ids={r.get("registry_id") for _,r in records(out/"manual-jobs.jsonl") if isinstance(r.get("registry_id"),int)}
    actual_source_attempt=(web_attempt|ats_attempt)&set(range(len(rows)))
    recorded_rows=(set(web)|ats_attempt|manual_ids)&set(range(len(rows)))
    missing_source_rows={i for i,r in enumerate(rows) if not (r.get("website") or r.get("careers_urls"))}
    registry_ats.configure(registry, out)
    boards=registry_ats.make_boards(rows)
    unsupported=set()
    for _,r in records(out/"discovered-boards.jsonl"):
        if not registry_ats.board(r.get("url","")):
            unsupported.add(str(r.get("key") or r.get("url")))
    report={
        "snapshot_at":registry_web.now(), "registry_rows":len(rows),
        "registry_rows_with_source_attempt":len(actual_source_attempt),
        "registry_rows_with_manual_evidence":len(manual_ids&set(range(len(rows)))),
        "registry_rows_with_status":len(recorded_rows),
        "registry_rows_without_status":len(rows)-len(recorded_rows),
        "registry_rows_missing_seed_url":len(missing_source_rows),
        "registry_rows_missing_seed_without_source_attempt":len(missing_source_rows-actual_source_attempt),
        "web_status_counts":dict(collections.Counter(r.get("status") for r in web.values())),
        "supported_ats_boards":len(boards), "supported_ats_attempted":len(set(ats)&set(boards)),
        "ats_status_counts":dict(collections.Counter(r.get("status") for r in ats.values())),
        "unsupported_discovered_board_keys":len(unsupported),
        "raw_source_records":dict(counts), "exported_source_identities":sum(statuses.values()),
        "description_coverage":dict(statuses),
        "note":"Source-requisition deduplication only; cross-source aliases may remain. Manual capture is supplied external evidence, not an independently fetched full JD. Not all sites were reachable; no eligibility or vacancy verification.",
    }
    tmp=out/"coverage.json.tmp"
    tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(out/"coverage.json")
    print(json.dumps(report,indent=2),flush=True)
    return report


async def collect(args):
    prepare(args.registry,args.output,allow_append=getattr(args,"allow_append",False))
    web_args=argparse.Namespace(registry=args.registry,output=args.output,workers=args.workers,host_delay=args.host_delay,timeout=args.timeout,max_pages=args.max_pages,max_companies=args.max_companies,include_excluded=True,retry_only=False)
    if args.phase in ("all","web"):
        await registry_web.main(web_args)
    if args.phase in ("all","ats"):
        await registry_ats.run(args.registry,args.output)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--phase",choices=("all","web","ats","export"),default="all")
    p.add_argument("--workers",type=int,default=16)
    p.add_argument("--host-delay",type=float,default=2)
    p.add_argument("--timeout",type=float,default=10)
    p.add_argument("--max-pages",type=int,default=80)
    p.add_argument("--max-companies",type=int,default=0,help="Optional limit for web lane only; 0 scans all")
    p.add_argument("--allow-append",action="store_true",help="Resume an existing checkpoint after appending rows to the exact original TSV prefix; rejects all edits/reordering")
    p.add_argument("--manual-evidence",type=Path,action="append",default=[],help="Import supplied employer role evidence JSONL (repeatable); original capture is preserved, absent explicit full-JD completeness stays partial")
    args=p.parse_args()
    if not 1<=args.workers<=64 or args.host_delay<2 or args.timeout<=0 or args.max_pages<1 or args.max_companies<0:
        p.error("workers must be 1–64; host delay >=2 seconds; positive page budget and timeout")
    if args.phase != "export":
        asyncio.run(collect(args))
    if args.manual_evidence:
        prepare(args.registry,args.output,allow_append=args.allow_append)
        for path in args.manual_evidence:
            print("MANUAL_EVIDENCE",path,"new records",import_manual_evidence(path,args.registry,args.output),flush=True)
    export(args.output,args.registry)


if __name__ == "__main__":
    main()
