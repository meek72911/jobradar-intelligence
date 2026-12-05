"use client";
import { useState } from "react";
import { apiFetch } from "../lib/supabaseClient";
import { CompetitionBadge } from "./ui";

const tailoringEnabled = process.env.NEXT_PUBLIC_ENABLE_TAILORING !== "false";

function ago(iso?: string | null): string {
  if (!iso) return "recently";
  const mins = Math.max(1, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${mins}m ago`;
  const h = Math.round(mins / 60);
  if (h < 48) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}

function readiness(m: any): number {
  if (m.status === "applied") return 100;
  if (m.status === "approved") return 90;
  if (m.tailored_diff_json) return 70;
  return 40;
}

export function JobCard({ match, onStatusChange }: { match: any; onStatusChange?: (status: string) => void }) {
  const p = match.postings ?? {};
  const c = p.companies ?? {};
  const officialUrl = typeof p.url === "string" && /^https?:\/\//i.test(p.url) ? p.url : null;
  const lastVerified = typeof p.last_verified_at === "string" && Number.isFinite(Date.parse(p.last_verified_at))
    ? p.last_verified_at : null;
  const [saved, setSaved] = useState(match.status === "saved");
  const [gone, setGone] = useState(match.status === "skipped" || match.status === "watch" ? match.status : null);
  const pct = typeof match.score === "number" ? Math.round(match.score * 100) : null;
  const hot = pct !== null && pct >= 80;
  const r = match.reasons_json ?? {};
  const ready = readiness({ ...match, status: saved ? match.status : match.status });

  const toggleSave = async () => {
    const next = saved ? "pending" : "saved";
    try {
      const res = await apiFetch(`/matches/${match.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: next }),
      });
      if (res.ok) { setSaved(!saved); onStatusChange?.(next); }
    } catch { /* offline: no-op */ }
  };

  const triage = async (status: "watch" | "skipped") => {
    const body: any = { status };
    if (status === "skipped") {
      const reason = typeof window !== "undefined"
        ? window.prompt("Why skip? (recorded as WHY NOT)", "Not a fit") : null;
      if (reason === null) return;
      body.reason = reason || "Skipped";
    }
    try {
      const res = await apiFetch(`/matches/${match.id}`, { method: "PATCH", body: JSON.stringify(body) });
      if (res.ok) setGone(status);
    } catch { /* offline: no-op */ }
  };

  if (gone === "skipped") return null;

  return (
    <article className="card oppcard">
      {hot && tailoringEnabled && <p className="kicker">HIGH-POTENTIAL OPPORTUNITY</p>}
      <div className="spread">
        <strong>{p.title ?? "Untitled role"}</strong>
        {tailoringEnabled && pct !== null && <span className="score">{pct}% Match</span>}
      </div>
      <div className="row small muted" style={{ margin: "6px 0" }}>
        <span>{c.name ?? "?"}</span><span>·</span><span>{p.location ?? "?"}</span>
        {p.posted_at && <span>Posted {ago(p.posted_at)}</span>}
        <span>{lastVerified ? <>Last checked <time dateTime={lastVerified}>{ago(lastVerified)}</time></> : "Verification pending"}</span>
      </div>
      <div className="row">
        {tailoringEnabled && <CompetitionBadge score={c.competition_score} />}
        {tailoringEnabled && r.role && <span className="pill">role: {r.role}</span>}
        {match.status !== "pending" && match.status !== "saved" && (
          <span className="pill">{match.status}</span>
        )}
      </div>
      {r.role && (
        <p className="small muted" style={{ margin: "8px 0 0" }}>
          {r.rule === "role_duties" && r.duty_evidence
            ? `The employer lists “${r.duty_evidence}”, which aligns with your ${r.role} preference`
            : `The role matches your ${r.role} preference`}
          {tailoringEnabled && typeof r.competition === "number" ? ` at competition ${r.competition.toFixed(2)}` : ""}.
        </p>
      )}
      {tailoringEnabled && <div className="readybar">
        <span className="small muted">Application readiness</span>
        <div className="fittrack"><div className="fitfill" style={{ width: `${ready}%` }} /></div>
        <em>{ready}%</em>
      </div>}
      <div className="row" style={{ marginTop: 10 }}>
        <a className="btn primary" href={`/review/${match.id}`} style={{ textDecoration: "none" }}>{tailoringEnabled ? "Review" : "Review & apply"}</a>
        {officialUrl && <a className="btn" href={officialUrl} target="_blank" rel="noreferrer">Official posting</a>}
        <button className="btn" onClick={toggleSave}>{saved ? "Saved ✓" : "Save"}</button>
        {tailoringEnabled && <button className="btn" onClick={() => triage("watch")}>{gone === "watch" ? "Watching" : "Watch"}</button>}
        {tailoringEnabled && <button className="btn" onClick={() => triage("skipped")}>Skip</button>}
      </div>
      {match.reasons_json?.skip_reason && (
        <p className="small muted" style={{ margin: "8px 0 0" }}>Why not: {match.reasons_json.skip_reason}</p>
      )}
    </article>
  );
}
