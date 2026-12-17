"""SQLite store (local/dev/bench backend). The canonical PostgreSQL schema is supabase/migrations/012_scoutforge.sql.
Writes are batched; frontier rows are leased so a crashed worker's work returns to the queue."""
from __future__ import annotations
import gzip
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from .urls import canonicalize, registrable_domain
from urllib.parse import urlsplit


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Store:
    def __init__(self, path: str = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript((Path(__file__).parent / "schema_sqlite.sql").read_text())
        self.db.executescript("CREATE INDEX IF NOT EXISTS ix_doc_hash ON documents(content_hash); CREATE INDEX IF NOT EXISTS ix_front_dom ON crawl_frontier(domain);")
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(job_identity)")}
        if "trust_state" not in cols:                    # migrate DBs written before trust states
            self.db.execute("ALTER TABLE job_identity ADD COLUMN trust_state TEXT DEFAULT 'candidate'")
        self._pending = 0

    # --- batching -------------------------------------------------------
    def begin(self):
        if not self._pending:
            self.db.execute("BEGIN")
        self._pending += 1

    def maybe_commit(self, every: int = 200, force: bool = False):
        if self._pending and (force or self._pending >= every):
            self.db.execute("COMMIT"); self._pending = 0

    def commit(self):
        self.maybe_commit(force=True)

    def rollback(self):
        if self.db.in_transaction:
            self.db.rollback()
        self._pending = 0

    # --- missions / domains --------------------------------------------
    def add_mission(self, objective: str, plan: dict) -> int:
        c = self.db.execute("INSERT INTO research_missions(objective,plan_json,created_at) VALUES(?,?,?)",
                            (objective, json.dumps(plan), now_iso()))
        return c.lastrowid

    def add_domain(self, domain: str, mission_id: int, source: str, source_ref: str = "") -> bool:
        t = now_iso()
        c = self.db.execute("INSERT OR IGNORE INTO discovered_domains(domain,mission_id,source,source_ref,first_seen,last_seen) VALUES(?,?,?,?,?,?)",
                            (domain, mission_id, source, source_ref, t, t))
        if c.rowcount == 0:
            self.db.execute("UPDATE discovered_domains SET last_seen=? WHERE domain=?", (t, domain))
        return c.rowcount > 0

    # --- frontier -------------------------------------------------------
    def enqueue(self, url: str, mission_id: int, depth: int, priority: float, frm: str = "") -> int | None:
        cu = canonicalize(url)
        if not cu:
            return None
        t = now_iso()
        sp = urlsplit(cu)
        host = sp.netloc
        reg = registrable_domain(sp.hostname or "")
        ukey = (host[4:] if host.startswith("www.") else host) + sp.path + ("?" + sp.query if sp.query else "")   # http/https and www/bare are one page
        c = self.db.execute("INSERT OR IGNORE INTO crawl_frontier(mission_id,url,ukey,domain,reg,depth,priority,discovered_from,first_seen,last_seen) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (mission_id, cu, ukey, host, reg, depth, priority, frm, t, t))
        return c.lastrowid if c.rowcount else None   # None => duplicate URL removed

    def expire_domain(self, reg: str, state: str = 'expired_budget') -> int:
        c = self.db.execute("UPDATE crawl_frontier SET state=?, last_seen=? WHERE reg=? AND state='queued' AND depth>0", (state, now_iso(), reg))
        return c.rowcount

    def requeue_expired_leases(self) -> int:
        c = self.db.execute("UPDATE crawl_frontier SET state='queued', lease_until=NULL WHERE state='leased' AND lease_until<?", (time.time(),))
        return c.rowcount

    def recover_all_leases(self) -> int:
        """Called on restart of a single-process crawler: nothing else holds a lease."""
        c = self.db.execute("UPDATE crawl_frontier SET state='queued', lease_until=NULL WHERE state='leased'")
        return c.rowcount

    def load_queued(self, limit: int = 100000):
        return self.db.execute("SELECT id,url,depth,priority FROM crawl_frontier WHERE state='queued' AND next_fetch_at<=? ORDER BY priority DESC LIMIT ?", (time.time(), limit)).fetchall()

    def lease(self, row_id: int, secs: float = 60.0) -> bool:
        self.db.execute("UPDATE crawl_frontier SET state='leased', lease_until=?, attempts=attempts+1 WHERE id=?", (time.time() + secs, row_id))
        return True                                      # single-process SQLite: the lease always takes

    def finish(self, row_id: int, state: str = "done", next_fetch_at: float = 0):
        self.db.execute("UPDATE crawl_frontier SET state=?, lease_until=NULL, next_fetch_at=?, last_seen=? WHERE id=?", (state, next_fetch_at, now_iso(), row_id))

    def attempts_of(self, row_id: int) -> int:
        r = self.db.execute("SELECT attempts FROM crawl_frontier WHERE id=?", (row_id,)).fetchone()
        return r[0] if r else 0

    def log_attempt(self, url, domain, status, error, latency_ms, nbytes, method, conditional, retry):
        self.db.execute("INSERT INTO crawl_attempts(url,domain,ts,status,error,latency_ms,bytes,method,conditional,retry) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (url, domain, time.time(), status, error, latency_ms, nbytes, method, int(conditional), retry))

    # --- documents ------------------------------------------------------
    def get_doc(self, url: str):
        return self.db.execute("SELECT id,etag,last_modified,content_hash,filtered_hash,interval_s,fetch_count,change_count FROM documents WHERE url=?", (url,)).fetchone()

    def upsert_doc(self, url, domain, page_type, etag, lm, chash, shash, fhash, interval_s, changed: bool, dup_of=None) -> int:
        t = now_iso()
        d = self.get_doc(url)
        if d is None:
            c = self.db.execute("INSERT INTO documents(url,domain,page_type,etag,last_modified,content_hash,simhash,filtered_hash,first_seen,last_seen,fetch_count,interval_s,dup_of) VALUES(?,?,?,?,?,?,?,?,?,?,1,?,?)",
                                (url, domain, page_type, etag, lm, chash, shash, fhash, t, t, interval_s, dup_of))
            return c.lastrowid
        self.db.execute("UPDATE documents SET etag=?,last_modified=?,content_hash=?,simhash=?,filtered_hash=?,last_seen=?,fetch_count=fetch_count+1,change_count=change_count+?,interval_s=? WHERE id=?",
                        (etag, lm, chash, shash, fhash, t, int(changed), interval_s, d[0]))
        return d[0]

    def touch_doc(self, doc_id: int, interval_s: float):
        self.db.execute("UPDATE documents SET last_seen=?,fetch_count=fetch_count+1,interval_s=? WHERE id=?", (now_iso(), interval_s, doc_id))

    def add_version(self, doc_id, chash, fhash, excerpt, raw: bytes | None):
        self.db.execute("INSERT INTO document_versions(document_id,observed_at,content_hash,filtered_hash,text_excerpt,raw_gz) VALUES(?,?,?,?,?,?)",
                        (doc_id, now_iso(), chash, fhash, excerpt[:2000], gzip.compress(raw, 3) if raw else None))

    def add_change(self, doc_id, url, kind, detail):
        self.db.execute("INSERT INTO change_events(document_id,url,observed_at,kind,detail) VALUES(?,?,?,?,?)", (doc_id, url, now_iso(), kind, detail[:2000]))

    # --- identities / evidence -----------------------------------------
    def upsert_company(self, company_id, domain, name, status):
        t = now_iso()
        self.db.execute("INSERT INTO company_identity(company_id,domain,name,first_seen,last_seen,status) VALUES(?,?,?,?,?,?) "
                        "ON CONFLICT(company_id) DO UPDATE SET last_seen=excluded.last_seen, name=COALESCE(NULLIF(excluded.name,''),name), "
                        "status=CASE WHEN company_identity.status='verified' THEN 'verified' ELSE excluded.status END", (company_id, domain, name, t, t, status))

    def upsert_job(self, job_id, company_id, title, location, apply_url, source_url, method) -> bool:
        t = now_iso()
        c = self.db.execute("INSERT OR IGNORE INTO job_identity(job_id,company_id,title,location,apply_url,source_url,first_seen,last_seen,evidence_method) VALUES(?,?,?,?,?,?,?,?,?)",
                            (job_id, company_id, title, location, apply_url, source_url, t, t, method))
        if c.rowcount == 0:
            if method == "jsonld":   # structured data upgrades a heuristic record
                self.db.execute("UPDATE job_identity SET last_seen=?, title=?, location=?, evidence_method=?, source_url=? WHERE job_id=?", (t, title, location, method, source_url, job_id))
            else:
                self.db.execute("UPDATE job_identity SET last_seen=? WHERE job_id=?", (t, job_id))
        return c.rowcount > 0

    def job_state(self, job_id) -> str | None:
        r = self.db.execute("SELECT trust_state FROM job_identity WHERE job_id=?", (job_id,)).fetchone()
        return r[0] if r else None

    def set_trust(self, job_id, to_state, reason, source_url="") -> bool:
        """Write a trust transition + its explanation. No-op when the state already holds."""
        cur = self.job_state(job_id)
        if cur is None or cur == to_state:
            return False
        self.db.execute("INSERT INTO job_trust_events(job_id,from_state,to_state,reason,source_url,observed_at) VALUES(?,?,?,?,?,?)",
                        (job_id, cur, to_state, reason[:300], source_url, now_iso()))
        self.db.execute("UPDATE job_identity SET trust_state=? WHERE job_id=?", (to_state, job_id))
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
        """candidate/structured_observed/active_verified jobs not re-confirmed since cutoff -> stale."""
        rows = self.db.execute("SELECT job_id FROM job_identity WHERE last_seen<? AND trust_state IN ('candidate','structured_observed','active_verified')", (cutoff_iso,)).fetchall()
        for (jid,) in rows:
            self.set_trust(jid, "stale", f"not re-confirmed since {cutoff_iso}")
        return len(rows)

    def jobs_by_apply_url(self, url: str) -> list:
        return [r[0] for r in self.db.execute("SELECT job_id FROM job_identity WHERE apply_url=?", (url,))]

    def add_evidence(self, kind, subject_id, claim, value, source_url, doc_id, method, status):
        self.db.execute("INSERT OR IGNORE INTO evidence(subject_kind,subject_id,claim,value,source_url,document_id,observed_at,method,status) VALUES(?,?,?,?,?,?,?,?,?)",
                        (kind, subject_id, claim, value[:500], source_url, doc_id, now_iso(), method, status))

    def add_entity(self, doc_id, kind, key, data):
        self.db.execute("INSERT OR REPLACE INTO extracted_entities(document_id,kind,key,data_json,observed_at) VALUES(?,?,?,?,?)", (doc_id, kind, key, json.dumps(data), now_iso()))

    # --- strategies -----------------------------------------------------
    def get_strategy(self, domain: str, page_type: str) -> str | None:
        r = self.db.execute("SELECT method FROM fetch_strategies WHERE domain=? AND page_type=? AND successes>0", (domain, page_type)).fetchone()
        return r[0] if r else None

    def record_strategy(self, domain, page_type, method, ok: bool):
        self.db.execute("INSERT INTO fetch_strategies(domain,page_type,method,successes,failures,updated_at) VALUES(?,?,?,?,?,?) "
                        "ON CONFLICT(domain,page_type) DO UPDATE SET method=excluded.method, successes=successes+excluded.successes, failures=failures+excluded.failures, updated_at=excluded.updated_at",
                        (domain, page_type, method, int(ok), int(not ok), now_iso()))

    def count(self, table: str, where: str = "1=1") -> int:
        return self.db.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]
