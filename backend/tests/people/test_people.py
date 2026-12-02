import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.people import identity as ident
from app.people.extract import extract_page, looks_like_name
from app.people.query import job_matches, parse
from app.people.safefetch import BlockedURL, SafeFetcher, resolve_public, validate_url
from app.people.search import search
from app.people.service import Service
from app.people.store import Store
from app.routes import people as routes
from benchmarks.people_benchmark import run as run_benchmark
from tests.people.fakeweb import PAGES, REDIRECTS, FakeWeb

AUTH = {"Authorization": "Bearer dev:u"}


def fresh():
    web = FakeWeb(PAGES, REDIRECTS)
    svc = Service(Store(), web)
    return svc, web


def ingest(svc, name, dom, **kw):
    cid = svc.upsert_company(name, dom, **kw)
    svc.crawl_people(cid)
    return cid


# ---- benchmark gate (acceptance) ----
def test_benchmark_acceptance():
    m = run_benchmark()
    assert m["pass"], m


# ---- SSRF ----
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://10.0.0.5/",
        "http://localhost/",
        "http://192.168.1.1/",
        "file:///etc/passwd",
        "ftp://x.com/",
        "http://user:pw@example.com/",
        "http://example.com:8080/",
        "http://[::ffff:127.0.0.1]/",
        "http://foo.internal/",
        "http://0.0.0.0/",
    ],
)
def test_ssrf_blocked(url):
    f = SafeFetcher(min_interval=0)
    r = f.get(url, robots=False)
    assert r.error.startswith("blocked") and r.status == 0


def test_validate_and_resolve():
    with pytest.raises(BlockedURL):
        validate_url("gopher://a.com")
    with pytest.raises(BlockedURL):
        resolve_public("127.0.0.1")
    assert resolve_public("8.8.8.8") == "8.8.8.8"


def test_dns_to_private_ip_blocked(monkeypatch):
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.1.2.3", 0))]
    )
    with pytest.raises(BlockedURL):
        resolve_public("evil-rebind.example")


# ---- robots ----
def test_robots_disallow_respected():
    svc, web = fresh()
    cid = ingest(svc, "Delta", "delta.example")
    assert svc.people_at(cid, include_former=True) == []
    assert "https://delta.example/team" not in web.fetched


def test_robots_unreachable_is_conservative():
    f = FakeWeb({}, status={"https://x.example/robots.txt": 503})
    assert f.get("https://x.example/team").robots_blocked


# ---- extraction / identity / contacts ----
def test_identical_names_not_merged():
    svc, _ = fresh()
    a = ingest(svc, "Acme AI", "acme.example")
    b = ingest(svc, "Beta Labs", "beta.example")
    pa = next(p for p in svc.people_at(a) if p["name"] == "Priya Nair")
    pb = next(p for p in svc.people_at(b) if p["name"] == "Priya Nair")
    assert pa["id"] != pb["id"] and pa["title"] != pb["title"]
    r = search(svc, "Find public business contact channels for Priya Nair")
    assert len(r["people"]) == 2 and any("not merged" in n for n in r["notes"])
    assert (
        pb["email_status"] == "NO PUBLIC BUSINESS EMAIL FOUND"
        and pa["email_status"] == "PUBLICLY OBSERVED"
    )


def test_former_employee_not_current():
    svc, _ = fresh()
    a = ingest(svc, "Acme AI", "acme.example")
    assert "Sam Joshi" not in [p["name"] for p in svc.people_at(a)]
    assert "Sam Joshi" in [p["name"] for p in svc.people_at(a, include_former=True)]


def test_no_freemail_or_foreign_domain_or_injected_email():
    svc, _ = fresh()
    a = ingest(svc, "Acme AI", "acme.example")
    emails = {
        r["email"]
        for r in svc.s.q("SELECT email FROM contacts WHERE company_id=?", (a,))
    }
    assert emails == {
        "priya.nair@acme.example",
        "anita@acme.example",
        "careers@acme.example",
    }


def test_every_email_has_evidence_and_schema_rejects_inferred():
    svc, _ = fresh()
    ingest(svc, "Acme AI", "acme.example")
    assert (
        svc.s.q("SELECT count(*) n FROM contacts WHERE evidence_id IS NULL")[0]["n"]
        == 0
    )
    with pytest.raises(sqlite3.IntegrityError):
        svc.s.db.execute(
            "INSERT INTO contacts(company_id,email,label,scope,evidence_id) VALUES('x','a@b.c','PATTERN_INFERRED','person',1)"
        )


def test_rebrand_redirect_offsite_not_trusted():
    svc, _ = fresh()
    cid = ingest(
        svc, "OldBrand", "oldbrand.example"
    )  # crawl uses /team redirect to other domain
    assert svc.people_at(cid, include_former=True) == []


def test_rebrand_with_alt_domain_accepted():
    pages = dict(PAGES)
    pages["https://oldbrand.example/team"] = PAGES["https://newbrand.example/team"]
    svc = Service(Store(), FakeWeb(pages, {}))
    cid = ingest(svc, "NewBrand", "newbrand.example", alt_domains=["oldbrand.example"])
    assert [p["name"] for p in svc.people_at(cid)] == ["Old Person"]


def test_jsonld_person():
    svc, _ = fresh()
    cid = ingest(svc, "Gamma", "gamma.example")
    p = svc.people_at(cid)[0]
    assert (
        p["name"] == "Leena Das"
        and p["business_emails"][0]["email"] == "leena@gamma.example"
    )
    assert p["confidence"] >= 0.7 and p["profile_url"].startswith(
        "https://www.linkedin.com/in/"
    )


def test_nav_cards_and_glued_text_rejected():
    html = "<div><h3>Trust Center</h3><p>Developer Portal</p></div><div><h3>David ParkVP Finance</h3><p>IT Manager</p></div><div><h3>Free Trial</h3><p>Tour the Product</p></div>"
    assert extract_page(html).people == []
    assert not looks_like_name("Senior ML Engineer")


def test_malformed_and_huge_html_do_not_crash():
    extract_page("<div><h3>A B<p>x" * 2000)
    extract_page("\x00<<<>>>&&&")


def test_board_member_not_employee():
    assert ident.role_category("Independent Director") == "board_or_advisor"
    assert ident.role_category("Head of Talent Acquisition") == "recruiting"


def test_possible_duplicates_flagged_not_merged():
    rows = [
        {"id": "a", "norm_name": "rahul verma"},
        {"id": "b", "norm_name": "rohit verma"},
        {"id": "c", "norm_name": "rahul vora"},
    ]
    d = ident.possible_duplicates(rows)
    assert (
        d["a"] == ["b"] and "c" not in d
    )  # same initial + surname flagged, different surname not
    rows[1]["norm_name"] = "sunil verma"
    assert ident.possible_duplicates(rows) == {}


# ---- query + search ----
def seed_jobs(svc):
    cid = svc.upsert_company("Acme AI", "acme.example")
    svc.crawl_people(cid)
    with svc.s.tx() as db:
        for t, l, u in [
            ("AI Solutions Engineer", "Pune, India", "https://acme.example/j/1"),
            ("Marketing Manager", "Pune", "https://acme.example/j/2"),
            ("ML Engineer", "Bengaluru", "https://acme.example/j/3"),
        ]:
            db.execute(
                "INSERT INTO jobs(id,company_id,title,location,department,url,source,collected_at) VALUES(?,?,?,?,?,?,?,?)",
                (u, cid, t, l, "", u, "test", "2026-12-02T00:00:00+00:00"),
            )
    return cid


def test_five_representative_queries():
    svc, _ = fresh()
    seed_jobs(svc)
    ingest(svc, "Beta Labs", "beta.example")
    A = search(svc, "Find startups in Pune hiring AI engineers")
    assert [j["title"] for j in A["companies"][0]["jobs"]] == ["AI Solutions Engineer"]
    B = search(
        svc,
        "Find AI startups in Pune hiring engineers and identify their publicly listed hiring managers or relevant professional contacts.",
    )
    assert any(
        p["name"] == "Priya Nair" and p["role_category"] == "recruiting"
        for p in B["people"]
    )
    C = search(svc, "Find software engineers working at Acme AI")
    assert {p["name"] for p in C["people"]} == {
        "Rahul Verma",
        "Dev Malik",
        "Kiran Shah",
    }
    D = search(svc, "Find public business contact channels for Meera Iyer")
    assert D["people"][0]["business_emails"][0]["email"] == "meera@beta.example"
    E = search(svc, "Show evidence that Priya Nair currently works at Acme AI")
    assert (
        E["people"][0]["evidence"]["url"] == "https://acme.example/team"
        and E["people"][0]["evidence"]["collected_at"]
    )
    F = search(
        svc,
        "Find recruiting contacts at companies currently hiring AI Solutions Engineers",
    )
    assert F["companies"] and F["companies"][0]["recruiting_contacts"]


def test_empty_and_unknown_states_are_honest():
    svc, _ = fresh()
    r = search(svc, "Find software engineers working at Nonexistent Corp")
    assert r["people"] == [] and "not in the registry" in r["empty_reason"]
    r = search(svc, "Find startups in Pune hiring quantum engineers")
    assert r["companies"] == [] and r["empty_reason"]


def test_job_match_rules():
    p = parse("startups in Pune hiring AI engineers")
    assert job_matches(
        {"title": "AI Engineer", "location": "Pune", "department": ""}, p
    )
    assert not job_matches(
        {"title": "AI Engineer", "location": "Mumbai", "department": ""}, p
    )
    assert not job_matches(
        {"title": "Sales Manager", "location": "Pune", "department": ""}, p
    )


# ---- API ----
def api(svc):
    routes._svc = svc
    return TestClient(app, raise_server_exceptions=False)


def test_api_auth_validation_and_shapes():
    svc, _ = fresh()
    seed_jobs(svc)
    c = api(svc)
    assert c.get("/people/search?q=hello").status_code == 401
    assert c.get("/people/search?q=x", headers=AUTH).status_code == 422
    r = c.get(
        "/people/search",
        params={"q": "Find recruiting contacts at Acme AI"},
        headers=AUTH,
    )
    assert r.status_code == 200
    p = r.json()["people"][0]
    pid = p["id"]
    assert c.get(f"/people/person/{pid}", headers=AUTH).json()["name"] == p["name"]
    eid = p["evidence"]["id"]
    assert (
        c.get(f"/people/evidence/{eid}", headers=AUTH).json()["url"]
        == "https://acme.example/team"
    )
    assert c.get("/people/person/nope", headers=AUTH).status_code == 404
    bad = c.post(
        "/people/companies", json={"name": "X", "domain": "127.0.0.1"}, headers=AUTH
    )
    assert bad.status_code == 422
    bad = c.post(
        "/people/companies", json={"name": "X", "domain": "localhost"}, headers=AUTH
    )
    assert bad.status_code == 422
    assert (
        c.post("/people/refresh", json={"company_id": "zzz"}, headers=AUTH).status_code
        == 404
    )
    assert (
        c.post(
            "/people/companies",
            json={"name": "X", "domain": "x.example", "slug": "a/../b"},
            headers=AUTH,
        ).status_code
        == 422
    )


def test_failure_modes_do_not_crash():
    web = FakeWeb({}, status={"https://down.example/": 500})
    svc = Service(Store(), web)
    cid = svc.upsert_company("Down", "down.example", "greenhouse", "x")
    st = svc.crawl_people(cid)
    assert st["people"] == 0
    assert svc.refresh_jobs(cid)["error"]


def test_large_page_is_bounded_in_time():
    import time

    h = (
        "<html><body>"
        + "".join(
            '<div class="c"><h3>Person Name</h3><p>Engineer</p></div>'
            for _ in range(6000)
        )
        + "</body></html>"
    )
    t = time.time()
    extract_page(h)
    assert time.time() - t < 5
