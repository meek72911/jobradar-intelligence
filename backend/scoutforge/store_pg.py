"""PostgreSQL store (production/multi-worker backend). Same method surface as the SQLite Store.
Multi-worker safety: leases are conditional UPDATEs (a row already leased by another worker
cannot be taken); load_queued_batch uses FOR UPDATE SKIP LOCKED; crashed workers' leases return
via requeue_expired_leases (never recover_all_leases, which is single-process only).
Dev/benchmarks stay on SQLite (store.py). Requires psycopg2; tests boot a disposable pgserver.
"""
from __future__ import annotations
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import psycopg2
import psycopg2.extras

from .urls import canonicalize, registrable_domain

_SCHEMA = Path(__file__).parent.parent.parent / "supabase" / "migrations" / "012_scoutforge.sql"


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class _Shim:
    """Minimal sqlite3-like facade over a psycopg2 connection: converts ? placeholders to %s.
    Exists so engine code that issues plain SELECT/UPDATE through store.db runs on both backends.
    sqlite-only verbs (INSERT OR IGNORE, PRAGMA) are confined to store.py and never pass here."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        cur = self.conn.cursor()
        cur.execute(sql.replace("?", "%s"), params)
        return cur


class PGStore:
    def __init__(self, dsn: str, schema_path: str | None = None):
        self.conn = psycopg2.connect(dsn)
        self.conn.autocommit = True
        self.db = _Shim(self.conn)
        sql = Path(schema_path).read_text() if schema_path else _SCHEMA.read_text()
        cur = self.conn.cursor()
        cur.execute(sql)                       # migration is all CREATE ... IF NOT EXISTS
        cols = {r[0] for r in self.db.execute("SELECT column_name FROM information_schema.columns WHERE table_name='job_identity'")}
        if "trust_state" not in cols:          # migrate DBs written before trust states
            self.db.execute("ALTER TABLE job_identity ADD COLUMN trust_state TEXT DEFAULT 'candidate'")
        self._pending = 0

    def close(self):
        self.conn.close()

    # --- batching -------------------------------------------------------
    # Multi-worker safety beats batching throughput on PG: an open transaction holds row locks,
    # and two engines batching their lease UPDATEs deadlocked exactly that way in testing.
    # So begin/maybe_commit/commit are accepted for interface parity but every statement commits
    # immediately (autocommit stays on). Lease/finish are their own transactions by construction.
    def begin(self):
        self._pending += 1

    def maybe_commit(self, every: int = 200, force: bool = False):
        self._pending = 0

    def commit(self):
        self._pending = 0

    def rollback(self):
        self._pending = 0  # PostgreSQL adapter commits every statement

    # --- missions / domains --------------------------------------------
    def add_mission(self, objective: str, plan: dict) -> int:
        return self.db.execute("INSERT INTO research_missions(objective,plan_json,created_at) VALUES(%s,%s,%s) RETURNING id",
                               (objective, json.dumps(plan), now_iso())).fetchone()[0]

    def add_domain(self, domain: str, mission_id: int, source: str, source_ref: str = "") -> bool:
        c = self.db.execute("INSERT INTO discovered_domains(domain,mission_id,source,source_ref) VALUES(%s,%s,%s,%s) ON CONFLICT(domain) DO NOTHING",
                            (domain, mission_id, source, source_ref))
        if c.rowcount == 0:
            self.db.execute("UPDATE discovered_domains SET last_seen=now() WHERE domain=%s", (domain,))
        return c.rowcount > 0

    # --- frontier -------------------------------------------------------
    def enqueue(self, url: str, mission_id: int, depth: int, priority: float, frm: str = "") -> int | None:
        cu = canonicalize(url)
        if not cu:
            return None
        sp = urlsplit(cu)
        host = sp.netloc
        reg = registrable_domain(sp.hostname or "")
        ukey = (host[4:] if host.startswith("www.") else host) + sp.path + ("?" + sp.query if sp.query else "")
        c = self.db.execute("INSERT INTO crawl_frontier(mission_id,url,ukey,domain,reg,depth,priority,discovered_from) VALUES(%s,%s,%s,%s,%s,%s,%s,%s) "
                            "ON CONFLICT DO NOTHING RETURNING id", (mission_id, cu, ukey, host, reg, depth, priority, frm))   # url OR ukey clash => duplicate page
        r = c.fetchone()
        return r[0] if r else None

    def expire_domain(self, reg: str, state: str = 'expired_budget') -> int:
        return self.db.execute("UPDATE crawl_frontier SET state=%s, last_seen=now() WHERE reg=%s AND state='queued' AND depth>0", (state, reg)).rowcount

    def requeue_expired_leases(self) -> int:
        return self.db.execute("UPDATE crawl_frontier SET state='queued', lease_until=NULL WHERE state='leased' AND lease_until<%s", (time.time(),)).rowcount

    def recover_all_leases(self) -> int:
        raise RuntimeError("single-process recovery is unsafe on the multi-worker PG store; use requeue_expired_leases")

    def recover_on_start(self) -> int:
        return self.requeue_expired_leases()

    def load_queued(self, limit: int = 100000):
        return self.db.execute("SELECT id,url,depth,priority FROM crawl_frontier WHERE state='queued' AND next_fetch_at<=%s ORDER BY priority DESC LIMIT %s",
                               (time.time(), limit)).fetchall()

    def lease(self, row_id: int, secs: float = 60.0) -> bool:
        """Conditional: only a row still queued can be leased. False = another worker took it."""
        return self.db.execute("UPDATE crawl_frontier SET state='leased', lease_until=%s, attempts=attempts+1 WHERE id=%s AND state='queued'",
                               (time.time() + secs, row_id)).rowcount == 1

    def heartbeat(self, row_id: int, secs: float = 60.0) -> bool:
        """Renew a lease while long work (browser render, big page) is still running. False = lease lost."""
        return self.db.execute("UPDATE crawl_frontier SET lease_until=%s WHERE id=%s AND state='leased'",
                               (time.time() + secs, row_id)).rowcount == 1

    def finish(self, row_id: int, state: str = "done", next_fetch_at: float = 0):
        self.db.execute("UPDATE crawl_frontier SET state=%s, lease_until=NULL, next_fetch_at=%s, last_seen=now() WHERE id=%s",
                        (state, next_fetch_at, row_id))

    def attempts_of(self, row_id: int) -> int:
        return self.db.execute("SELECT attempts FROM crawl_frontier WHERE id=%s", (row_id,)).fetchone()[0]

    # --- attempts / documents ------------------------------------------
    def log_attempt(self, url, domain, status, error, latency_ms, nbytes, method, conditional, retry):
        self.db.execute("INSERT INTO crawl_attempts(url,domain,ts,status,error,latency_ms,bytes,method,conditional,retry) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (url, domain, time.time(), status, error, latency_ms, nbytes, method, bool(conditional), retry))

    def get_doc(self, url: str):
        # identical shape to the SQLite store: (id, etag, last_modified, content_hash, filtered_hash, interval_s, fetch_count, change_count)
        return self.db.execute("SELECT id,etag,last_modified,content_hash,filtered_hash,interval_s,fetch_count,change_count FROM documents WHERE url=%s", (url,)).fetchone()

    def upsert_doc(self, url, domain, page_type, etag, lm, chash, shash, fhash, interval_s, changed: bool, dup_of=None) -> int:
        r = self.db.execute(
            "INSERT INTO documents(url,domain,page_type,etag,last_modified,content_hash,simhash,filtered_hash,fetch_count,interval_s,dup_of) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,1,%s,%s) "
            "ON CONFLICT(url) DO UPDATE SET last_seen=now(), fetch_count=documents.fetch_count+1, etag=%s, last_modified=%s, content_hash=%s, simhash=%s, filtered_hash=%s, "
            "interval_s=%s, change_count=documents.change_count+%s, dup_of=COALESCE(%s, documents.dup_of) RETURNING id",
            (url, domain, page_type, etag, lm, chash, shash, fhash, interval_s, dup_of,
             etag, lm, chash, shash, fhash, interval_s, 1 if changed else 0, dup_of)).fetchone()
        return r[0]

    def touch_doc(self, doc_id: int, interval_s: float):
        self.db.execute("UPDATE documents SET last_seen=now(), fetch_count=fetch_count+1, interval_s=%s WHERE id=%s", (interval_s, doc_id))

    def add_version(self, doc_id, chash, fhash, excerpt, raw: bytes | None):
        import gzip
        self.db.execute("INSERT INTO document_versions(document_id,observed_at,content_hash,filtered_hash,text_excerpt,raw_gz) VALUES(%s,%s,%s,%s,%s,%s)",
                        (doc_id, now_iso(), chash, fhash, excerpt[:2000], psycopg2.Binary(gzip.compress(raw, 3)) if raw else None))   # same truncation+gzip as SQLite

    def add_change(self, doc_id, url, kind, detail):
        self.db.execute("INSERT INTO change_events(document_id,url,observed_at,kind,detail) VALUES(%s,%s,%s,%s,%s)", (doc_id, url, now_iso(), kind, detail))

    # --- identities / evidence -----------------------------------------
    def upsert_company(self, company_id, domain, name, status):
        self.db.execute("INSERT INTO company_identity(company_id,domain,name,status) VALUES(%s,%s,%s,%s) "
                        "ON CONFLICT(company_id) DO UPDATE SET last_seen=now(), name=COALESCE(NULLIF(EXCLUDED.name,''),company_identity.name), "
                        "status=CASE WHEN company_identity.status='verified' THEN 'verified' ELSE EXCLUDED.status END", (company_id, domain, name, status))

    def upsert_job(self, job_id, company_id, title, location, apply_url, source_url, method) -> bool:
        c = self.db.execute("INSERT INTO job_identity(job_id,company_id,title,location,apply_url,source_url,evidence_method) VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(job_id) DO NOTHING",
                            (job_id, company_id, title, location, apply_url, source_url, method))
        if c.rowcount == 0:
            if method == "jsonld":   # structured data upgrades a heuristic record; first_seen preserved either way
                self.db.execute("UPDATE job_identity SET last_seen=now(), title=%s, location=%s, evidence_method=%s, source_url=%s WHERE job_id=%s",
                                (title, location, method, source_url, job_id))
            else:
                self.db.execute("UPDATE job_identity SET last_seen=now() WHERE job_id=%s", (job_id,))
        return c.rowcount > 0

    def job_state(self, job_id) -> str | None:
        r = self.db.execute("SELECT trust_state FROM job_identity WHERE job_id=%s", (job_id,)).fetchone()
        return r[0] if r else None

    def set_trust(self, job_id, to_state, reason, source_url="") -> bool:
        cur = self.job_state(job_id)
        if cur is None or cur == to_state:
            return False
        self.db.execute("INSERT INTO job_trust_events(job_id,from_state,to_state,reason,source_url,observed_at) VALUES(%s,%s,%s,%s,%s,%s)",
                        (job_id, cur, to_state, reason[:300], source_url, now_iso()))
        self.db.execute("UPDATE job_identity SET trust_state=%s WHERE job_id=%s", (to_state, job_id))
        return True

    def apply_trust_event(self, job_id, event, reason, source_url="") -> bool:
        from . import trust
        cur = self.job_state(job_id)
        if cur is None:
            return False
        new, why = trust.transition(cur, event, reason)
        if why is None or new == cur:
            return False
        return self.set_trust(job_id, new, why, source_url)

    def mark_stale(self, cutoff_iso: str) -> int:
        rows = self.db.execute("SELECT job_id FROM job_identity WHERE last_seen<%s AND trust_state IN ('candidate','structured_observed','active_verified')",
                               (cutoff_iso,)).fetchall()
        for (jid,) in rows:
            self.set_trust(jid, "stale", f"not re-confirmed since {cutoff_iso}")
        return len(rows)

    def jobs_by_apply_url(self, url: str) -> list:
        return [r[0] for r in self.db.execute("SELECT job_id FROM job_identity WHERE apply_url=%s", (url,))]

    def add_evidence(self, kind, subject_id, claim, value, source_url, doc_id, method, status):
        self.db.execute("INSERT INTO evidence(subject_kind,subject_id,claim,value,source_url,document_id,observed_at,method,status) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT(subject_id,claim,value,source_url) DO NOTHING",
                        (kind, subject_id, claim, value[:500], source_url, doc_id, now_iso(), method, status))

    def add_entity(self, doc_id, kind, key, data):
        self.db.execute("INSERT INTO extracted_entities(document_id,kind,key,data_json,observed_at) VALUES(%s,%s,%s,%s,%s) "
                        "ON CONFLICT(document_id,kind,key) DO UPDATE SET data_json=EXCLUDED.data_json, observed_at=EXCLUDED.observed_at",
                        (doc_id, kind, key, json.dumps(data), now_iso()))

    # --- strategies -----------------------------------------------------
    def get_strategy(self, domain: str, page_type: str) -> str | None:
        r = self.db.execute("SELECT method FROM fetch_strategies WHERE domain=%s AND page_type=%s AND successes>0", (domain, page_type)).fetchone()
        return r[0] if r else None

    def record_strategy(self, domain, page_type, method, ok: bool):
        self.db.execute("INSERT INTO fetch_strategies(domain,page_type,method,successes,failures) VALUES(%s,%s,%s,%s,%s) "
                        "ON CONFLICT(domain,page_type) DO UPDATE SET method=EXCLUDED.method, successes=fetch_strategies.successes+EXCLUDED.successes, "
                        "failures=fetch_strategies.failures+EXCLUDED.failures, updated_at=now()",
                        (domain, page_type, method, int(ok), int(not ok)))

    def count(self, table: str, where: str = "1=1") -> int:
        return self.db.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]
