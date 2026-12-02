"""Read-only API over ScoutForge crawl results (additive; does not touch existing routes or tables)."""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from ..core.auth import current_user_id

router = APIRouter(prefix="/scoutforge")
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,24}$")


def _db() -> sqlite3.Connection:
    path = os.environ.get(
        "SCOUTFORGE_DB",
        str(Path(__file__).resolve().parents[2] / ".data" / "scoutforge.db"),
    )
    if path != ":memory:" and not Path(path).exists():
        raise HTTPException(404, "no ScoutForge results yet")
    c = sqlite3.connect(
        f"file:{path}?mode=ro" if path != ":memory:" else path, uri=path != ":memory:"
    )
    c.row_factory = sqlite3.Row
    return c


@router.get("/stats")
def stats(uid: str = Depends(current_user_id)):
    c = _db()
    one = lambda q: c.execute(q).fetchone()[0]
    return {
        "domains": one("select count(*) from discovered_domains"),
        "companies": one("select count(*) from company_identity"),
        "companies_verified": one(
            "select count(*) from company_identity where status='verified'"
        ),
        "jobs": one("select count(*) from job_identity"),
        "jobs_structured": one(
            "select count(*) from job_identity where evidence_method='jsonld'"
        ),
        "documents": one("select count(*) from documents"),
        "pages_attempted": one(
            "select count(*) from crawl_attempts where method='http'"
        ),
    }


@router.get("/jobs")
def jobs(
    domain: str = Query(..., description="company domain, e.g. acme.com"),
    uid: str = Depends(current_user_id),
):
    d = domain.lower().strip()
    if not DOMAIN_RE.match(d):
        raise HTTPException(422, "bad domain")
    c = _db()
    rows = c.execute(
        "select j.job_id,j.title,j.location,j.apply_url,j.source_url,j.evidence_method,j.first_seen,j.last_seen from job_identity j "
        "join company_identity c using(company_id) where c.domain=?",
        (d,),
    ).fetchall()
    return {
        "domain": d,
        "jobs": [
            dict(r)
            | {
                "confidence": "verified"
                if r["evidence_method"] == "jsonld"
                else "inferred"
            }
            for r in rows
        ],
    }


@router.get("/evidence")
def evidence(
    subject_id: str = Query(..., max_length=64), uid: str = Depends(current_user_id)
):
    c = _db()
    rows = c.execute(
        "select claim,value,source_url,observed_at,method,status from evidence where subject_id=? limit 100",
        (subject_id,),
    ).fetchall()
    return {"subject_id": subject_id, "evidence": [dict(r) for r in rows]}
