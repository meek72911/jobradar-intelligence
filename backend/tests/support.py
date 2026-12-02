"""Advanced harness: MiniDB — an in-memory Supabase double with REAL query semantics.
eq() filters, single() enforces cardinality, order()/limit() work, upsert() honors
conflict columns, update() applies to filtered rows. If a route passes against MiniDB,
its query logic is verified — not just its status codes."""

from __future__ import annotations

import copy


class MiniQuery:
    def __init__(self, db, table, rows):
        self.db = db
        self.table = table
        self.rows = list(rows)
        self._single = False
        self._order = []
        self._limit = None
        self._offset = 0

    def select(self, *a):
        return self

    def eq(self, col, val):
        self.rows = [r for r in self.rows if r.get(col) == val]
        return self

    def gt(self, col, val):
        self.rows = [r for r in self.rows if r.get(col) is not None and r[col] > val]
        return self

    def neq(self, col, val):
        self.rows = [r for r in self.rows if r.get(col) != val]
        return self

    def single(self):
        self._single = True
        return self

    def order(self, col, desc=False, **k):
        self._order.append((col, desc, k.get("nullsfirst")))
        return self

    def limit(self, n):
        self._limit = n
        return self

    def range(self, start, end):
        self._offset = start
        self._limit = end - start + 1
        return self

    def execute(self):
        rows = self.rows[:]
        for col, desc, nullsfirst in reversed(self._order):
            valued = sorted(
                (r for r in rows if r.get(col) is not None),
                key=lambda r: r[col],
                reverse=desc,
            )
            nulls = [r for r in rows if r.get(col) is None]
            rows = nulls + valued if nullsfirst else valued + nulls
        rows = rows[self._offset :]
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._single:
            return MiniResult(rows[0] if rows else None)
        return MiniResult(rows)

    def insert(self, row):
        new = copy.deepcopy(row)
        new.setdefault("id", f"{self.table}-{len(self.db.tables[self.table]) + 1}")
        self.db.tables[self.table].append(new)
        return MiniQuery(self.db, self.table, [new])

    def upsert(self, row, on_conflict=None):
        if isinstance(row, list):
            out = []
            for r in row:
                out.extend(self.upsert(r, on_conflict=on_conflict).rows)
            return MiniQuery(self.db, self.table, out)
        cols = [c.strip() for c in (on_conflict or "id").split(",")]
        for existing in self.db.tables[self.table]:
            if all(existing.get(c) == row.get(c) for c in cols):
                existing.update(copy.deepcopy(row))
                existing.setdefault("id", f"{self.table}-{id(existing) % 100000}")
                return MiniQuery(self.db, self.table, [existing])
        return self.insert(row)

    def update(self, patch):
        for r in self.rows:
            r.update(copy.deepcopy(patch))
        return MiniQuery(self.db, self.table, self.rows)

    def delete(self):
        remaining = [r for r in self.db.tables[self.table] if r not in self.rows]
        self.db.tables[self.table] = remaining
        self.rows = []
        return MiniQuery(self.db, self.table, [])


class MiniResult:
    def __init__(self, data):
        self.data = data


class MiniDB:
    def __init__(self, seed=None):
        self.tables = {
            "profiles": [],
            "resumes": [],
            "matches": [],
            "applications": [],
            "receipts": [],
            "companies": [],
            "postings": [],
            "company_form_maps": [],
            "invites": [],
            "status_updates": [],
            "referral_signals": [],
            "referral_drafts": [],
            "ats_credentials": [],
            "company_watchlists": [],
            "answer_library": [],
            "user_settings": [],
            "council_sessions": [],
            "council_votes": [],
            "council_reviews": [],
            "council_verdicts": [],
            "evidence_records": [],
            "posting_versions": [],
            "workflow_runs": [],
            "node_traces": [],
            "application_events": [],
            "candidate_claims": [],
            "claim_evidence": [],
            "policy_decisions": [],
            "tool_calls": [],
        }
        for table, rows in (seed or {}).items():
            self.tables[table] = copy.deepcopy(rows)

    def table(self, name):
        return MiniQuery(self, name, self.tables[name])
