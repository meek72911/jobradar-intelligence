"""ScoutForge engine: persistent frontier + async fetch workers + extraction + evidence + change detection."""
from __future__ import annotations
import asyncio
import time
from collections import Counter
from urllib.parse import urlsplit

from . import changes
from . import trust
from .extract import extract, is_detail_url
from .fetcher import Fetcher, HostGate
from .frontier import Frontier, classify, score
from .identity import company_id, job_id
from .robots import RobotsCache
from .simhash import SimIndex, simhash
from .store import Store, now_iso
from .urls import canonicalize, is_crawlable_path, registrable_domain, same_site


MAX_ROBOTS_BYTES = 500 * 1024


class SimulatedCrash(Exception):
    pass


class Config:
    def __init__(self, **kw):
        self.policy = "priority"            # fifo | priority | semantic
        self.concurrency = 64
        self.per_host = 1                   # in-flight per host
        self.per_host_delay = 1.0           # seconds between requests to same host
        self.max_pages_per_domain = 8
        self.max_depth = 3
        self.max_attempts = 3
        self.timeout = 10.0
        self.max_bytes = 1_000_000
        self.max_links_per_page = 40
        self.max_queue = 200000              # global back-pressure: beyond this only confirmed careers links are queued
        self.store_raw = False              # compressed raw HTML only when enabled
        self.min_revisit = 3600.0
        self.max_revisit = 30 * 86400.0
        self.conditional = True
        self.batch_commit = 200
        self.skip_crawl_delay_over = 300.0   # hosts demanding a longer Crawl-delay are skipped, never hammered
        self.browser = None                 # BrowserFetcher or None
        self.allow_private = False          # TEST/BENCH ONLY: local fixtures
        self.suffix_map = None
        self.allow_any_port = False
        self.__dict__.update(kw)


class Engine:
    def __init__(self, store: Store, cfg: Config | None = None):
        self.store, self.cfg = store, cfg or Config()
        self.fr = Frontier(self.cfg.policy, self.cfg.per_host_delay, self.cfg.per_host)
        self.robots = RobotsCache()
        self.sim = SimIndex()
        self.hash_doc: dict[str, int] = {}
        self.fetched_per_domain: Counter = Counter()
        self.enq_per_domain: Counter = Counter()
        self.hosts_of: dict[str, set] = {}
        self.m = Counter()
        self.lat: list[float] = []
        self.domains_visited: set[str] = set()
        self.domains_ok: set[str] = set()
        self.t_start = 0.0
        self.crash_after: int | None = None   # test hook: simulate hard crash after N page fetches

    # ---- seeding ----
    def seed(self, mission_id: int, domain: str, source: str, ref: str = "", scheme: str = "https", port: int | None = None):
        d = domain.lower().strip()
        self.store.begin()
        self.store.add_domain(d, mission_id, source, ref)
        host = d if not port else f"{d}:{port}"
        rid = self.store.enqueue(f"{scheme}://{host}/", mission_id, 0, score(f"{scheme}://{host}/", 0, "", self.cfg.policy), "seed")
        self.store.maybe_commit(self.cfg.batch_commit)
        return rid

    def load_state(self, revisit: bool = False):
        self.store.commit()
        recover = getattr(self.store, "recover_on_start", None) or self.store.recover_all_leases
        self.m["recovered_leases"] += recover()
        if revisit:
            self.store.db.execute("UPDATE crawl_frontier SET state='queued' WHERE state='done' AND next_fetch_at>0 AND next_fetch_at<=?", (time.time(),))
        for row in self.store.db.execute("SELECT reg, count(*) FROM crawl_frontier WHERE state IN ('done','failed','robots_blocked') GROUP BY reg"):
            self.fetched_per_domain[row[0]] = row[1]
        for row in self.store.db.execute("SELECT reg, count(*) FROM crawl_frontier GROUP BY reg"):
            self.enq_per_domain[row[0]] = row[1]
        for (h, i) in self.store.db.execute("SELECT content_hash,id FROM documents"):
            self.hash_doc[h] = i
        for rid, url, depth, prio in self.store.load_queued():
            self.fr.push(url, depth, "", rid, prio)

    def _exhaust(self, reg: str):
        """Domain budget spent: expire every still-queued low-value task in one statement and drop it from memory."""
        n = self.store.expire_domain(reg)
        self.fr.drop_hosts(self.hosts_of.get(reg, ()))
        self.m["expired_budget"] += n

    # ---- robots ----
    async def _robots_state(self, f: Fetcher, url: str) -> str:
        """'allow' | 'deny' | 'retry' (robots.txt could not be fetched yet; try again before giving up)."""
        origin = RobotsCache.origin(url)
        if not self.robots.known(origin):
            r = await f.fetch(origin + "/robots.txt", max_bytes=MAX_ROBOTS_BYTES, max_redirects=5)
            self.m["http_requests"] += 1; self.m["robots_requests"] += 1
            self.store.log_attempt(origin + "/robots.txt", urlsplit(origin).netloc, r.status, r.error, r.latency_ms, r.nbytes, "robots", False, 0)
            self.robots.set_from(origin, r.status if not r.error else None, r.body)
            cd = self.robots.crawl_delay(url)
            if cd:
                h = urlsplit(origin).netloc.lower()
                self.fr.set_host_delay(h, cd)            # no cap: honour the site's Crawl-delay
                f.gate.set_delay(h, cd)
                self.m["crawl_delay_hosts"] += 1
        if not self.robots.known(origin):
            return "retry"
        return "allow" if self.robots.allowed(url) else "deny"

    async def _robots_ok(self, f: Fetcher, url: str) -> bool:
        return (await self._robots_state(f, url)) == "allow"

    # ---- one page ----
    async def _process(self, f: Fetcher, item):
        cfg, st = self.cfg, self.store
        url, host = item.url, item.host
        dom = host
        reg = registrable_domain(host)
        self.hosts_of.setdefault(reg, set()).add(host)
        self.domains_visited.add(registrable_domain(dom.split(':')[0]))
        try:
            if self.fetched_per_domain[reg] >= cfg.max_pages_per_domain and item.depth > 0:
                st.begin(); st.finish(item.row_id, "budget_skipped"); st.maybe_commit(cfg.batch_commit)
                self.m["budget_skipped"] += 1
                return
            rs = await self._robots_state(f, url)
            if rs == "retry":
                self.m["robots_retry"] += 1
                st.begin(); st.finish(item.row_id, "queued", time.time() + 3); st.maybe_commit(cfg.batch_commit)
                self.fr.next_ok[host] = time.monotonic() + 3; self.fr.push(url, item.depth, "", item.row_id, item.prio)
                return
            cdv = self.robots.crawl_delay(url)
            if rs == "allow" and cdv and cdv > cfg.skip_crawl_delay_over:
                self.m["skipped_crawl_delay"] += 1
                st.begin(); st.finish(item.row_id, "skipped_crawl_delay"); st.maybe_commit(cfg.batch_commit)
                return
            if rs == "deny":
                self.m["robots_blocked"] += 1
                if self.robots.fail.get(RobotsCache.origin(url)):
                    self.m["robots_unreachable"] += 1
                st.begin(); st.finish(item.row_id, "robots_blocked"); st.maybe_commit(cfg.batch_commit)
                return
            doc = st.get_doc(url) if cfg.conditional else None
            ptype, _ = classify(url)
            if self.fetched_per_domain[reg] >= cfg.max_pages_per_domain and item.depth > 0:
                st.begin(); st.finish(item.row_id, "budget_skipped"); st.maybe_commit(cfg.batch_commit)
                self.m["budget_skipped"] += 1
                return
            self.fetched_per_domain[reg] += 1
            self.m["urls_attempted"] += 1
            if self.fetched_per_domain[reg] >= cfg.max_pages_per_domain:
                self._exhaust(reg)
            retry = st.attempts_of(item.row_id) - 1
            async def rok(u): return await self._robots_ok(f, u)
            r = await f.fetch(url, etag=doc[1] or "" if doc else "", last_modified=doc[2] or "" if doc else "", robots_ok=rok)
            self.m["http_requests"] += 1
            self.m["bytes"] += r.nbytes
            self.lat.append(r.latency_ms)
            st.begin()
            st.log_attempt(url, dom, r.status, r.error, r.latency_ms, r.nbytes, "http", bool(doc and (doc[1] or doc[2])), retry)
            if r.error.startswith("blocked") or r.error.startswith("robots"):
                self.m["blocked_ssrf_or_robots"] += 1
                st.finish(item.row_id, "blocked"); st.maybe_commit(cfg.batch_commit); return
            transient = r.error == "timeout" or r.error.startswith("connect-error") or r.error.startswith("network") or r.status >= 500 or r.status == 429
            if transient:
                self.m["errors"] += 1
                if st.attempts_of(item.row_id) < cfg.max_attempts:
                    back = min(2 ** st.attempts_of(item.row_id), 30)
                    ra = r.headers.get("retry-after", "")
                    if ra.isdigit():
                        back = min(int(ra), 60)
                    self.fr.next_ok[host] = time.monotonic() + back
                    self.m["retries"] += 1
                    self.fetched_per_domain[reg] -= 1
                    st.finish(item.row_id, "queued", time.time() + back)
                    self.fr.push(url, item.depth, "", item.row_id, item.prio)
                else:
                    st.finish(item.row_id, "failed")
                st.maybe_commit(cfg.batch_commit); return
            if r.status == 304 and doc:
                self.m["http_304"] += 1; self.m["http_2xx_or_304"] += 1
                iv = changes.next_interval(doc[5], False, cfg.min_revisit, cfg.max_revisit)
                st.touch_doc(doc[0], iv); st.finish(item.row_id, "done", time.time() + iv); st.maybe_commit(cfg.batch_commit)
                return
            if not (200 <= r.status < 300) or r.error:
                self.m["http_non2xx"] += 1
                if r.status in (404, 410):
                    gone = set(st.jobs_by_apply_url(url))
                    pj = job_id(company_id(dom), "", "", url)
                    if st.job_state(pj):
                        gone.add(pj)
                    for jid in gone:
                        st.apply_trust_event(jid, "gone", f"apply URL returned HTTP {r.status}", url)
                st.finish(item.row_id, "failed" if r.status >= 400 else "done"); st.maybe_commit(cfg.batch_commit); return
            self.m["http_2xx"] += 1; self.m["http_2xx_or_304"] += 1
            self.domains_ok.add(registrable_domain(dom.split(':')[0]))
            await self._handle_body(f, item, r, doc, ptype)
            st.maybe_commit(cfg.batch_commit)
            if self.crash_after and self.m["urls_attempted"] >= self.crash_after:
                raise SimulatedCrash("simulated-crash")
        finally:
            self.fr.done(host)

    async def _handle_body(self, f, item, r, doc, ptype):
        cfg, st = self.cfg, self.store
        url, dom = item.url, item.host
        reg = registrable_domain(dom)
        method = "http"
        ex = extract(url, r.body)
        if ex.js_shell:
            self.m["js_shell_detected"] += 1
            if cfg.browser is not None and cfg.browser.available:
                html = await cfg.browser.render(url, allow_private=cfg.allow_private)
                self.m["browser_fallbacks"] += 1
                if html:
                    ex = extract(url, html); method = "browser"
                    st.record_strategy(dom, ptype, "browser", True)
                    self.m["browser_success"] += 1
                else:
                    st.record_strategy(dom, ptype, "browser", False)
                    self.m["browser_fail"] += 1
        else:
            st.record_strategy(dom, ptype, "http", True)
        self.m["pages_extracted"] += 1
        chash = changes.sha(r.body)
        ftxt = changes.filtered_text(ex.text)
        fhash = changes.sha(ftxt)
        sh = simhash(ftxt)
        dup_of = self.hash_doc.get(chash)
        old_jobs = set()
        if dup_of is not None and not (doc and doc[0] == dup_of):
            self.m["exact_dup_content"] += 1
            st.upsert_doc(url, dom, ptype, r.headers.get("etag", ""), r.headers.get("last-modified", ""), chash, str(sh), fhash, cfg.min_revisit, False, dup_of)
            st.finish(item.row_id, "done"); return        # no extraction/link expansion for exact duplicate
        near = self.sim.find(sh) if sh and not doc else None
        if near is not None:
            self.m["near_dup_content"] += 1
        self.sim.add(sh)
        changed = bool(doc and doc[4] != fhash)
        iv = cfg.min_revisit if not doc else changes.next_interval(doc[5], changed, cfg.min_revisit, cfg.max_revisit)
        did = st.upsert_doc(url, dom, ptype, r.headers.get("etag", ""), r.headers.get("last-modified", ""), chash, str(sh), fhash, iv, changed)
        self.hash_doc[chash] = did
        if not doc or changed or (doc and doc[3] != chash):
            st.add_version(did, chash, fhash, ex.text[:2000], r.body.encode() if cfg.store_raw else None)
        if doc and doc[3] != chash:
            prev = {row[0] for row in st.db.execute("SELECT key FROM extracted_entities WHERE document_id=? AND kind='job'", (did,))}
            now_keys = set()
            cid0 = company_id(dom)
            for j in ex.jobs:
                now_keys.add(job_id(cid0, j.title, j.location, j.apply_url))
            kind = changes.classify_change(doc[4] or "", fhash, prev, now_keys)
            st.add_change(did, url, kind, f"jobs {len(prev)}->{len(now_keys)}" if kind == "jobs_changed" else kind)
            self.m["change_" + kind] += 1
        # company + evidence
        cid = company_id(dom)
        name = ex.company_name
        verified = bool(ex.org.get("name")) or bool(name and item.depth == 0 and name.lower().split()[0] in dom.lower())
        if item.depth == 0 or ex.org:
            st.upsert_company(cid, registrable_domain(dom.split(":")[0]), name, "verified" if verified else "candidate")
            if name:
                st.add_evidence("company", cid, "official_site_name", name, url, did, "jsonld" if ex.org.get("name") else "title/og", "verified" if verified else "inferred")
        for cl in ex.careers_links[:3]:
            st.add_evidence("company", cid, "careers_url", cl, url, did, "link", "inferred")
        useful = False
        sig, sig_reason = trust.detail_signal(ex.text)
        for j in ex.jobs:
            jid = job_id(cid, j.title, j.location, j.apply_url)
            new = st.upsert_job(jid, cid, j.title, j.location, j.apply_url, url, j.method)
            st.add_entity(did, "job", jid, {"title": j.title, "location": j.location, "apply_url": j.apply_url, "method": j.method, "description": j.description, "date_posted": j.date_posted, "raw": j.raw, "description_status": "published_jsonld" if j.method == "jsonld" and j.description else "missing"})
            st.add_evidence("job", jid, "open_role", j.title, url, did, j.method, j.status)
            if new:
                st.set_trust(jid, trust.initial_state(j.method), f"first seen via {j.method} on a crawled page", url)
            elif j.method == "jsonld":
                st.apply_trust_event(jid, "structured_seen", "JSON-LD JobPosting seen again", url)
            self.m["jobs_seen"] += 1; useful = True
            if new and method == "browser":
                self.m["jobs_browser_only"] += 1          # jobs HTTP alone would never have found
            if not new:
                self.m["job_dup_merged"] += 1
        if sig and is_detail_url(url):                       # only a job's OWN detail page can promote/demote;
            targets = set(st.jobs_by_apply_url(url))          # a listing page with apply buttons is not proof per role
            path_jid = job_id(cid, "", "", url)            # detail-path identity ignores title/location/scheme/port
            if st.job_state(path_jid):
                targets.add(path_jid)
            for jid in targets:
                st.apply_trust_event(jid, "detail_open" if sig == "open" else "detail_closed", sig_reason, url)
        if ex.org or ex.careers_links or name:
            useful = useful or bool(ex.org)
        if useful:
            self.m["pages_useful"] += 1
        # links
        if near is None and item.depth < cfg.max_depth:
            n = 0
            careers = set(ex.careers_links)
            over = self.fr.size > cfg.max_queue
            cand = [(au, anchor, score(au, item.depth + 1, anchor, cfg.policy) + (0.6 if au in careers and cfg.policy != "fifo" else 0.0))
                    for au, anchor in ex.links if same_site(url, au) and is_crawlable_path(au) and (not over or au in careers)]
            if cfg.policy != "fifo":
                cand.sort(key=lambda c: -c[2])
            for au, anchor, pr in cand:
                if n >= cfg.max_links_per_page or self.enq_per_domain[reg] >= cfg.max_pages_per_domain * 3:
                    break
                rid = st.enqueue(au, 0, item.depth + 1, pr, url)
                if rid is None:
                    self.m["dup_urls_removed"] += 1
                else:
                    self.enq_per_domain[reg] += 1
                    self.fr.push(canonicalize(au), item.depth + 1, anchor, rid, pr); n += 1
        st.finish(item.row_id, "done", time.time() + iv)

    # ---- run loop ----
    async def run(self, max_seconds: float | None = None, revisit: bool = False, on_idle_exit: bool = True):
        self.load_state(revisit)
        from concurrent.futures import ThreadPoolExecutor
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(32, thread_name_prefix='dns'))
        self.t_start = time.perf_counter()
        tasks: set[asyncio.Task] = set()
        self.gate = HostGate(self.cfg.per_host_delay, self.cfg.per_host)
        async with Fetcher(gate=self.gate, concurrency=self.cfg.concurrency, per_host=max(2, self.cfg.per_host), timeout=self.cfg.timeout,
                           max_bytes=self.cfg.max_bytes, allow_private=self.cfg.allow_private,
                           suffix_map=self.cfg.suffix_map, allow_any_port=self.cfg.allow_any_port) as f:
            self.fetcher = f
            crashed = None
            while True:
                if max_seconds and time.perf_counter() - self.t_start > max_seconds:
                    break
                while len(tasks) < self.cfg.concurrency:
                    it = self.fr.pop_ready()
                    if not it:
                        break
                    self.store.begin()
                    if self.store.lease(it.row_id) is False:      # another worker took it (PG multi-worker)
                        self.store.maybe_commit(self.cfg.batch_commit); continue
                    self.store.maybe_commit(self.cfg.batch_commit)
                    t = asyncio.ensure_future(self._process(f, it)); tasks.add(t)
                if not tasks:
                    w = self.fr.next_wait()
                    if w is None:
                        break
                    await asyncio.sleep(min(w, 0.5)); continue
                w = self.fr.next_wait()
                done, tasks = await asyncio.wait(tasks, timeout=min(w, 0.25) if w is not None else 0.25, return_when=asyncio.FIRST_COMPLETED)
                for d in done:
                    if d.exception():
                        if isinstance(d.exception(), SimulatedCrash):
                            crashed = d.exception(); break
                        self.m["worker_exceptions"] += 1
                if crashed:
                    for t in tasks: t.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                    break
            if tasks and not crashed:
                await asyncio.gather(*tasks, return_exceptions=True)
        self.elapsed = time.perf_counter() - self.t_start
        if self.cfg.browser is not None:
            await self.cfg.browser.aclose()
        if crashed:
            self.store.rollback()  # discard uncommitted batch and release SQLite lock
            return self.summary(crashed=True)
        self.store.commit()
        return self.summary()

    def summary(self, crashed: bool = False) -> dict:
        lat = sorted(self.lat)
        el = max(getattr(self, "elapsed", 0.001), 0.001)
        p = lambda q: round(lat[min(len(lat) - 1, int(q * len(lat)))], 1) if lat else 0
        d = dict(self.m)
        d.update(elapsed_s=round(el, 2), crashed=crashed,
                 domains_visited=len(self.domains_visited), domains_with_2xx=len(self.domains_ok),
                 pages_per_s=round(self.m["urls_attempted"] / el, 1), pages_per_hour_measured_rate=round(self.m["urls_attempted"] / el * 3600),
                 domains_per_hour_measured_rate=round(len(self.domains_visited) / el * 3600),
                 latency_avg_ms=round(sum(lat) / len(lat), 1) if lat else 0, latency_p95_ms=p(0.95),
                 error_rate=round(self.m["errors"] / max(1, self.m["http_requests"]), 4))
        return d
