"""SQLite evidence store. Schema itself enforces: every contact row has an evidence
row and a label from the allowed set (no inferred/guessed emails can be stored)."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS companies(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, domain TEXT NOT NULL, alt_domains TEXT DEFAULT '',
  ats TEXT DEFAULT '', slug TEXT DEFAULT '', crawled_at TEXT DEFAULT '', jobs_at TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id), title TEXT, location TEXT,
  department TEXT, url TEXT UNIQUE, posted_at TEXT DEFAULT '', source TEXT, collected_at TEXT);
CREATE TABLE IF NOT EXISTS evidence(
  id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL, collected_at TEXT NOT NULL,
  snippet TEXT NOT NULL, kind TEXT NOT NULL, http_status INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS people(
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id), name TEXT NOT NULL,
  norm_name TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL, role_category TEXT NOT NULL,
  profile_url TEXT DEFAULT '', confidence REAL NOT NULL, pages_seen INTEGER NOT NULL,
  evidence_id INTEGER NOT NULL REFERENCES evidence(id), first_seen TEXT, last_seen TEXT);
CREATE TABLE IF NOT EXISTS contacts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, company_id TEXT NOT NULL REFERENCES companies(id),
  person_id TEXT REFERENCES people(id), email TEXT NOT NULL,
  label TEXT NOT NULL CHECK(label IN ('PUBLICLY_OBSERVED')),
  scope TEXT NOT NULL CHECK(scope IN ('person','company_role','company_unattributed')),
  evidence_id INTEGER NOT NULL REFERENCES evidence(id), UNIQUE(company_id,email,person_id));
CREATE INDEX IF NOT EXISTS ix_jobs_company ON jobs(company_id);
CREATE INDEX IF NOT EXISTS ix_people_company ON people(company_id);
"""


class Store:
    def __init__(self, path: str = ":memory:"):
        self.path = path
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        with self.lock:
            try:
                yield self.db
                self.db.commit()
            except Exception:
                self.db.rollback()
                raise

    def q(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def add_evidence(
        self, url: str, at: str, snippet: str, kind: str, status: int
    ) -> int:
        cur = self.db.execute(
            "INSERT INTO evidence(url,collected_at,snippet,kind,http_status) VALUES(?,?,?,?,?)",
            (url, at, snippet[:400], kind, status),
        )
        return int(cur.lastrowid)
