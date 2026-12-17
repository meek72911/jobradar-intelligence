"""Deterministic local fixture web: N virtual company domains (cN.test) served by one aiohttp process via Host header.
SYNTHETIC. Used for correctness tests and controlled throughput benchmarks; never equate with public-web performance."""
from __future__ import annotations
import asyncio
import hashlib
import json
import re
import time
from functools import lru_cache

from aiohttp import web

TITLES = ["Backend Engineer", "Frontend Engineer", "ML Engineer", "DevOps Engineer", "Data Scientist", "Product Designer",
          "Site Reliability Engineer", "Mobile Developer", "Security Engineer", "Account Executive"]
LOCS = ["Pune, IN", "Bengaluru, IN", "Remote", "Mumbai, IN", "Hyderabad, IN"]


def h(n: int, salt: str) -> int:
    return int.from_bytes(hashlib.blake2b(f"{n}:{salt}".encode(), digest_size=4).digest(), "big")


def kind(n: int) -> str:
    r = h(n, "kind") % 100
    if r < 55: return "jsonld"
    if r < 80: return "links"
    if r < 88: return "js"          # JS-rendered shell
    if r < 92: return "slow"
    if r < 95: return "flaky"       # 503 on first request to each page
    if r < 97: return "norobots_careers"   # robots disallows /careers
    return "empty"                  # no jobs, just a brochure


def jobs_of(n: int, version: int = 0) -> list[tuple[str, str]]:
    k = kind(n)
    if k in ("empty",):
        return []
    cnt = h(n, "cnt") % 4 + (1 if k != "empty" else 0)
    out, seen = [], set()
    for i in range(cnt + (1 if version else 0)):
        t, l = TITLES[h(n, f"t{i}") % len(TITLES)], LOCS[h(n, f"l{i}") % len(LOCS)]
        if (t, l) not in seen:
            seen.add((t, l)); out.append((t, l))
    return out


def slug(t, l): return re.sub(r"[^a-z0-9]+", "-", f"{t}-{l}".lower()).strip("-")


CLOSED_DOMAINS: set[int] = set()   # tests opt in: these domains' job detail pages say the role is closed


def domain_n(host: str) -> int | None:
    m = re.match(r"^(?:www\.)?c(\d+)\.test$", host.split(":")[0])
    return int(m.group(1)) if m else None


def page(title, body, head=""):
    return f"<!doctype html><html><head><title>{title}</title>{head}</head><body>{body}</body></html>"


def lorem(n, salt, words=120):
    vocab = "platform data cloud customers product build ship scale team mission growth secure fast reliable pipeline model deploy latency users".split()
    return " ".join(vocab[h(n, f"{salt}{i}") % len(vocab)] for i in range(words))


@lru_cache(maxsize=50000)
def render(n: int, path: str, version: int = 0) -> tuple[int, str, str]:
    k, name = kind(n), f"Company {n}"
    nav = '<nav><a href="/about">About</a> <a href="/careers">Careers</a> <a href="/blog">Blog</a> <a href="/contact">Contact</a> <a href="/products">Products</a></nav>'
    junk = " ".join(f'<a href="/p/{i}">Product page {i}</a>' for i in range(12))
    if path == "/":
        if k == "js":
            return 200, "text/html", f'<!doctype html><html><head><title>{name}</title></head><body><div id="root"></div><script src="/app.js"></script></body></html>'
        og = f'<meta property="og:site_name" content="{name}">' if h(n, "og") % 3 else ""
        ld = f'<script type="application/ld+json">{json.dumps({"@type": "Organization", "name": name, "url": f"http://c{n}.test/"})}</script>' if k == "jsonld" else ""
        lead = (junk + nav) if h(n, "layout") % 2 else nav      # half of the sites list many junk links before the nav
        tail = "" if h(n, "layout") % 2 else junk
        return 200, "text/html", page(f"{name} | AI startup", lead + f"<h1>{name}</h1><p>{lorem(n, 'home')}</p>" + tail, og + ld)
    if path == "/app.js":
        data = f"<nav><a href='/careers'>Careers</a> <a href='/about'>About</a></nav><h1>Company {n}</h1><p>{lorem(n, 'home')}</p>"
        return 200, "application/javascript", f"document.getElementById('root').innerHTML={json.dumps(data)};document.title='Company {n}';"
    if path == "/about":
        return 200, "text/html", page(f"About {name}", nav + f"<p>{name} was founded in {2015 + h(n, 'yr') % 10}. {lorem(n, 'about')}</p>")
    if path == "/contact":
        return 200, "text/html", page("Contact", nav + f'<p>Reach us: <a href="mailto:hello@c{n}.test">hello@c{n}.test</a></p>')
    if path in ("/blog", "/products"):
        return 200, "text/html", page(path[1:].title(), nav + f"<p>{lorem(n, path)}</p>")
    if path.startswith("/p/"):
        return 200, "text/html", page("Product", nav + f"<p>{lorem(n, path, 60)}</p><p>Updated {version}</p>")
    if path in ("/careers", "/jobs"):
        js = jobs_of(n, version)
        cand = "".join(f'<li><a href="/jobs/{slug(t, l)}">{t}</a> <span>{l}</span></li>' for t, l in js)
        banner = '<div>We use cookies to improve your experience</div><div>Last updated 2026-01-01 10:00</div>'
        return 200, "text/html", page(f"Careers at {name}", nav + f"<h1>Careers</h1>{banner}<ul>{cand}</ul>" if js else nav + "<h1>Careers</h1><p>No open roles right now.</p>")
    m = re.match(r"^/jobs/([a-z0-9-]+)$", path)
    if m:
        for t, l in jobs_of(n, version):
            if slug(t, l) == m.group(1):
                ld = ""
                if k == "jsonld":
                    ld = '<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@type": "JobPosting", "title": t, "description": f"<p>{lorem(n, t, 40)}</p>",
                          "datePosted": "2026-11-01", "jobLocation": {"@type": "Place", "address": {"addressLocality": l.split(",")[0], "addressCountry": "IN"}},
                          "url": f"http://c{n}.test/jobs/{m.group(1)}"}) + "</script>"
                if n in CLOSED_DOMAINS:
                    return 200, "text/html", page(f"{t} at {name}", nav + f"<h1>{t}</h1><p>This position is no longer available.</p><p>{lorem(n, t, 60)}</p>", ld)
                return 200, "text/html", page(f"{t} at {name}", nav + f"<h1>{t}</h1><p>{l}</p><p>{lorem(n, t, 80)}</p><button>Apply now</button>", ld)
    return 404, "text/html", page("Not found", "nope")


def make_app(n_domains: int, state: dict | None = None):
    state = state if state is not None else {}
    state.setdefault("hits", 0); state.setdefault("version", 0); state.setdefault("seen", {})

    async def handler(req: web.Request):
        state["hits"] += 1
        state.setdefault("paths", []).append((req.host, req.path))
        host = req.host
        n = domain_n(host)
        path = req.path
        if n is None or n >= n_domains:
            return web.Response(status=404, text="no such host")
        k = kind(n)
        if path == "/robots.txt" and state.get("robots_text") is not None:
            return web.Response(text=state["robots_text"])
        if path == "/robots.txt":
            return web.Response(text="User-agent: *\nDisallow: /careers\nDisallow: /jobs\n" if k == "norobots_careers" else "User-agent: *\nDisallow: /private\nCrawl-delay: 0\n")
        m = re.match(r"^/hop/(\d+)$", path)
        if m:
            raise web.HTTPFound(f"http://c{m.group(1)}.test:{req.url.port}/careers")
        if path == "/redir":
            raise web.HTTPFound("/")
        if host.startswith("www."):
            raise web.HTTPMovedPermanently(f"http://c{n}.test{('' if req.host.endswith('.test') else '')}{path}")
        key = (n, path)
        if k == "slow":
            await asyncio.sleep(state.get("slow_s", 1.5))
        if k == "flaky":
            c = state["seen"].get(key, 0); state["seen"][key] = c + 1
            if c == 0:
                return web.Response(status=503, headers={"Retry-After": "1"}, text="try later")
        ver = state["version"] if path.startswith(("/careers", "/jobs", "/p/")) else 0
        status, ctype, body = render(n, path, ver)
        etag = '"' + hashlib.blake2b(body.encode(), digest_size=6).hexdigest() + '"'
        if status == 200 and req.headers.get("If-None-Match") == etag:
            return web.Response(status=304, headers={"ETag": etag})
        return web.Response(status=status, body=body.encode(), content_type=ctype.split(";")[0], headers={"ETag": etag} if status == 200 else {})

    app = web.Application()
    app.router.add_route("GET", "/{tail:.*}", handler)
    app["state"] = state
    return app


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765); ap.add_argument("--domains", type=int, default=20000)
    a = ap.parse_args()
    web.run_app(make_app(a.domains), host="127.0.0.1", port=a.port, print=None, access_log=None)


if __name__ == "__main__":
    main()
