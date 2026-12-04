"use client";
import { useEffect, useMemo, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";
import { JobCard } from "../../../components/JobCard";
import { EmptyState, HealthBanner, KpiCard } from "../../../components/ui";

const tailoringEnabled = process.env.NEXT_PUBLIC_ENABLE_TAILORING !== "false";

type State = "idle" | "loading" | "error" | "ready";

export default function Feed() {
  const [items, setItems] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const [visible, setVisible] = useState(30);
  const [state, setState] = useState<State>("idle");
  const [mode, setMode] = useState("For you");
  const [box, setBox] = useState("All");
  const [targets, setTargets] = useState<Set<string>>(new Set());
  const [refreshing, setRefreshing] = useState(false);
  const [refreshMessage, setRefreshMessage] = useState("");

  useEffect(() => {
    if (typeof window !== "undefined") {
      const initial = new URLSearchParams(window.location.search).get("q");
      if (initial) setQ(initial);
    }
    currentUserId().then((uid) => {
      if (!uid) { setState("idle"); return; }
      setState("loading");
      apiFetch(`/feed/${uid}?limit=300&compact=true`)
        .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then((d) => { setItems(d); setState("ready"); })
        .catch(() => setState("error"));
      apiFetch(`/brief/${uid}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((b) => { if (b) setBrief(b); })
        .catch(() => {});
      apiFetch(`/watchlist/${uid}`)
        .then((r) => (r.ok ? r.json() : []))
        .then((w: any[]) => setTargets(new Set(w.map((x) => x.company_id))))
        .catch(() => {});
    });
  }, []);

  const compOf = (m: any) => (m.reasons_json?.competition ?? m.postings?.companies?.competition_score ?? 1);
  const ageH = (m: any) => {
    const t = m.postings?.posted_at ?? m.postings?.first_seen_at;
    return t ? (Date.now() - new Date(t).getTime()) / 3600000 : 1e9;
  };
  const STARTUP_SOURCES = new Set(["yc", "wellfound", "hn", "producthunt", "startup"]);
  const coSrc = (m: any) => String(m.postings?.companies?.source ?? "").toLowerCase();
  const coId = (m: any) => m.postings?.company_id;
  const filtered = useMemo(() => {
    let list = items;
    // Saved box: All / Saved / Watch / Target Company (watchlist = target cos)
    if (box === "Saved") list = list.filter((m) => m.status === "saved");
    else if (box === "Watch") list = list.filter((m) => m.status === "watch");
    else if (box === "Target Company") list = list.filter((m) => targets.has(m.postings?.company_id));
    else list = list.filter((m) => m.status !== "skipped");
    // Discovery modes (§43): For you / Fresh / Low competition / Startups /
    // Target Companies / Hidden gems / All Jobs
    const sorted = [...list];
    if (mode === "Fresh") sorted.sort((a, b) => ageH(a) - ageH(b));
    else if (mode === "Low competition") sorted.sort((a, b) => compOf(a) - compOf(b));
    else if (mode === "Startups")
      sorted.sort((a, b) => Number(STARTUP_SOURCES.has(coSrc(b))) - Number(STARTUP_SOURCES.has(coSrc(a))));
    else if (mode === "Target Companies") sorted.sort((a, b) => Number(targets.has(coId(b))) - Number(targets.has(coId(a))));
    else if (mode === "Hidden gems")
      sorted.sort((a, b) => (compOf(a) - ageH(a) / 1000) - (compOf(b) - ageH(b) / 1000));
    else if (mode !== "All Jobs") sorted.sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
    const s = q.toLowerCase();
    if (!s) return sorted;
    return sorted.filter((m) =>
      `${m.postings?.title} ${m.postings?.companies?.name} ${m.postings?.location}`.toLowerCase().includes(s));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, q, mode, box, targets]);

  useEffect(() => setVisible(30), [q, mode, box]);

  const pending = items.filter((m) => m.status === "pending").length;
  const [pre, setPre] = useState("");
  const [brief, setBrief] = useState<any>(null);

  const pretailorAll = async () => {
    const uid = await currentUserId();
    if (!uid) return;
    setPre("Tailoring pending matches…");
    try {
      const r = await apiFetch(`/tailoring/pretailor/${uid}`, { method: "POST" });
      const j = await r.json();
      setPre(`Done: ${j.tailored} tailored, ${j.blocked} blocked by fabrication check.`);
    } catch {
      setPre("Pre-tailor failed — is the API running?");
    }
  };

  const updateShortlist = async () => {
    setRefreshing(true);
    setRefreshMessage("");
    try {
      const uid = await currentUserId();
      if (!uid) throw new Error("Sign in first");
      const ranked = await apiFetch(`/matching/run/${uid}`, { method: "POST" });
      if (!ranked.ok) throw new Error("Matching failed");
      const response = await apiFetch(`/feed/${uid}?limit=300&compact=true`);
      if (!response.ok) throw new Error("Feed failed");
      const matches = await response.json();
      setItems(matches);
      setState("ready");
      setBrief(null);
      setRefreshMessage("Shortlist updated from the verified catalog.");
    } catch {
      setRefreshMessage("Could not update your shortlist. Try again.");
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <div>
      <div className="spread" style={{ flexWrap: "wrap", gap: 8 }}>
        <h1 style={{ margin: 0 }}>Your shortlist</h1>
        {state !== "idle" && <button className="btn" disabled={refreshing || state === "loading"} onClick={updateShortlist}>
          {refreshing ? "Updating…" : "Update shortlist"}
        </button>}
      </div>
      {refreshMessage && <p className="small muted" role="status">{refreshMessage}</p>}
      {brief && (
        <div className="card">
          <div className="spread"><strong>Morning brief</strong><span className="pill">{brief.checked} checked</span></div>
          <p className="small muted">
            {brief.matched} match your profile · {brief.strong} strong ·{" "}
            {brief.low_competition} low-competition · {brief.high_opportunity} high-opportunity
          </p>
          {brief.top?.map((t: any, i: number) => (
            <div key={i} className="small" style={{ padding: "6px 0", borderTop: "1px solid var(--border)" }}>
              <strong>{t.title}</strong> @ {t.company} — {t.opportunity}% · {t.competition}
              <br /><span className="muted">{(t.why ?? []).join(" · ")}</span>
            </div>
          ))}
        </div>
      )}
      <div className="kpis">
        <KpiCard label="Matches" value={String(items.length)} />
        <KpiCard label="Pending review" value={String(pending)} />
        <KpiCard label="Approved" value={String(items.filter((m) => m.status === "approved").length)} />
        <KpiCard label="Applied" value={String(items.filter((m) => m.status === "applied").length)} />
      </div>
      <div className="chips">
        {["For you", "Fresh", "Low competition", "Startups", "Target Companies", "Hidden gems", "All Jobs"].map((x) => (
          <button key={x} className={`chipbtn${mode === x ? " on" : ""}`} onClick={() => setMode(x)}>{x}</button>
        ))}
      </div>
      <div className="chips">
        {["All", "Saved", "Watch", "Target Company"].map((x) => (
          <button key={x} className={`chipbtn${box === x ? " on" : ""}`} onClick={() => setBox(x)}>{x}</button>
        ))}
      </div>
      <div className="row" style={{ marginBottom: 12 }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter this view…" aria-label="Filter matches" style={{ flex: 1, maxWidth: 320 }} />
        {tailoringEnabled && <button className="btn" onClick={pretailorAll}>Tailor all pending</button>}
      </div>
      {pre && <p className="small muted">{pre}</p>}
      {state === "idle" && <EmptyState title="Sign in to see your shortlist" />}
      {state === "loading" && <><div className="skel" style={{ height: 84, marginBottom: 12 }} /><div className="skel" style={{ height: 84 }} /></>}
      {state === "error" && <div className="error">Feed failed to load. <button className="btn" onClick={() => location.reload()}>Retry</button></div>}
      {state === "ready" && filtered.length === 0 && <EmptyState title="No matches in this view" hint="Clear your filters or update your shortlist." />}
      {state === "ready" && filtered.slice(0, visible).map((m) => <JobCard key={m.id} match={m} />)}
      {state === "ready" && filtered.length > visible && (
        <div className="row">
          <button className="btn" onClick={() => setVisible((n) => n + 30)}>Show more matches</button>
          <span className="small muted">Showing {visible} of {filtered.length}</span>
        </div>
      )}
      <HealthBanner stale={[]} />
    </div>
  );
}
