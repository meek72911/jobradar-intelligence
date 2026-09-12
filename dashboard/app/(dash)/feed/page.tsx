"use client";
import { useEffect, useMemo, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";
import { JobCard } from "../../../components/JobCard";
import { EmptyState, HealthBanner, KpiCard } from "../../../components/ui";

type State = "idle" | "loading" | "error" | "ready";

export default function Feed() {
  const [items, setItems] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const [state, setState] = useState<State>("idle");

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) { setState("idle"); return; }
      setState("loading");
      apiFetch(`/feed/${uid}`)
        .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then((d) => { setItems(d); setState("ready"); })
        .catch(() => setState("error"));
      apiFetch(`/brief/${uid}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((b) => { if (b) setBrief(b); })
        .catch(() => {});
    });
  }, []);

  const filtered = useMemo(() => {
    const s = q.toLowerCase();
    if (!s) return items;
    return items.filter((m) =>
      `${m.postings?.title} ${m.postings?.companies?.name} ${m.postings?.location}`.toLowerCase().includes(s));
  }, [items, q]);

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

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Feed <span className="muted small">low competition first</span></h1>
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
      <div className="row" style={{ marginBottom: 12 }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter this view…" aria-label="Filter matches" style={{ flex: 1, maxWidth: 320 }} />
        <button className="btn" onClick={pretailorAll}>Tailor all pending</button>
      </div>
      {pre && <p className="small muted">{pre}</p>}
      {state === "idle" && <EmptyState title="Sign in first" hint="Go to /login, or set user_id in localStorage for backend-only dev." />}
      {state === "loading" && <><div className="skel" style={{ height: 84, marginBottom: 12 }} /><div className="skel" style={{ height: 84 }} /></>}
      {state === "error" && <div className="error">Feed failed to load. <button className="btn" onClick={() => location.reload()}>Retry</button></div>}
      {state === "ready" && filtered.length === 0 && <EmptyState title="No matches" hint="Run matching, or loosen title filters." />}
      {state === "ready" && filtered.map((m) => <JobCard key={m.id} match={m} />)}
      <HealthBanner stale={[]} />
    </div>
  );
}
