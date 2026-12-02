"""JobRadar Intelligence API: typed responses, additive routes under /people."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..core.auth import current_user_id
from ..people.safefetch import SafeFetcher
from ..people.search import search as run_search
from ..people.service import Service
from ..people.store import Store

router = APIRouter(prefix="/people")
_svc: Service | None = None
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,24}$")


def get_service() -> Service:
    global _svc
    if _svc is None:
        path = os.environ.get(
            "PEOPLE_DB",
            str(Path(__file__).resolve().parents[2] / ".data" / "people.db"),
        )
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        _svc = Service(
            Store(path),
            SafeFetcher(
                min_interval=float(os.environ.get("PEOPLE_MIN_INTERVAL", "1.0"))
            ),
        )
        for c in json.loads(
            (
                Path(__file__).resolve().parents[1] / "people" / "registry.json"
            ).read_text()
        ):
            _svc.upsert_company(
                c["name"], c["domain"], c["ats"], c["slug"], c.get("alt_domains")
            )
    return _svc


class AddCompany(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    domain: str
    ats: str = ""
    slug: str = Field("", max_length=80, pattern=r"^[A-Za-z0-9_-]*$")
    alt_domains: list[str] = []


class Refresh(BaseModel):
    company_id: str


@router.get("/search")
def search(
    q: str = Query(min_length=2, max_length=300),
    limit: int = Query(20, ge=1, le=50),
    uid: str = Depends(current_user_id),
):
    return run_search(get_service(), q, limit)


@router.get("/companies")
def companies(uid: str = Depends(current_user_id)):
    s = get_service().s
    return {
        "companies": s.q(
            "SELECT c.id,c.name,c.domain,c.ats,c.crawled_at,c.jobs_at,"
            "(SELECT count(*) FROM jobs j WHERE j.company_id=c.id) jobs,"
            "(SELECT count(*) FROM people p WHERE p.company_id=c.id) people FROM companies c ORDER BY c.name"
        )
    }


@router.post("/companies")
def add_company(body: AddCompany, uid: str = Depends(current_user_id)):
    if os.environ.get("JOBRADAR_MANUAL_HOST") == "1":
        raise HTTPException(403, "Shared company intake is managed by the operator")
    doms = [body.domain.lower().strip(), *[d.lower().strip() for d in body.alt_domains]]
    if not all(DOMAIN_RE.match(d) for d in doms):
        raise HTTPException(422, "invalid domain")
    if body.ats not in ("", "greenhouse", "lever", "ashby"):
        raise HTTPException(422, "unsupported ats")
    return {
        "id": get_service().upsert_company(
            body.name, doms[0], body.ats, body.slug, doms[1:]
        )
    }


@router.post("/refresh")
def refresh(body: Refresh, uid: str = Depends(current_user_id)):
    svc = get_service()
    if not svc.company_row(body.company_id):
        raise HTTPException(404, "unknown company")
    return {
        "jobs": svc.refresh_jobs(body.company_id),
        "people": svc.crawl_people(body.company_id),
    }


@router.get("/person/{pid}")
def person(pid: str, uid: str = Depends(current_user_id)):
    svc = get_service()
    r = svc.s.q("SELECT * FROM people WHERE id=?", (pid,))
    if not r:
        raise HTTPException(404, "unknown person")
    return svc.person_view(r[0], svc.company_row(r[0]["company_id"]))


@router.get("/evidence/{eid}")
def evidence(eid: int, uid: str = Depends(current_user_id)):
    r = get_service().s.q("SELECT * FROM evidence WHERE id=?", (eid,))
    if not r:
        raise HTTPException(404, "unknown evidence")
    return r[0]
