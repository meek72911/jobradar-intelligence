"use client";
import { useState } from "react";
import { apiFetch } from "../lib/supabaseClient";
import { CompetitionBadge } from "./ui";

export function ago(iso?: string | null): string {
  if (!iso) return "recently";
  const mins = Math.max(1, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${mins}m ago`;
  const h = Math.round(mins / 60);
  if (h < 48) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}

function compLabel(score?: number | null): string {
  if (score == null) return "n/a";
  if (score < 0.4) return "LOW";
  if (score < 0.7) return "MED";
  return "HIGH";
}

/** Top opportunity card — facts only from the match record, never fabricated. */
export function TopOppCard({ match }: { match: any }) {
  const p = match.postings ?? {};
  const c = p.companies ?? {};
  const r = match.reasons_json ?? {};
  const pct = typeof match.score === "number" ? Math.round(match.score * 100) : null;
  const [saved, setSaved] = useState(match.status === "saved");
  const comp = r.competition ?? c.competition_score ?? null;
  const verified = Boolean(p.url);

  const toggleSave = async () => {
    const next = saved ? "pending" : "saved";
    try {
      const res = await apiFetch(`/matches/${match.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: next }),
      });
      if (res.ok) setSaved(!saved);
    } catch {
      /* offline: no-op */
    }
  };

  const why: string[] = [];
  if (pct !== null) why.push(`${pct}% candidate fit`);
  if (verified) why.push("Employer source verified");
  if (p.posted_at ?? p.first_seen_at) why.push(`Posted ${ago(p.posted_at ?? p.first_seen_at)}`);
  if (typeof comp === "number") why.push(`${compLabel(comp)} competition estimate`);
  if (typeof r.requirements === "number") why.push(`${r.requirements} requirements covered`);
  if (r.role) why.push(`Strong ${r.role} overlap`);

  return (
    <article className="card oppcard">
      <div className="spread">
        <strong>{p.title ?? "Untitled role"}</strong>
        {pct !== null && <span className="score">{pct}% Match</span>}
      </div>
      <div className="row small muted" style={{ margin: "6px 0" }}>
        <span>{c.name ?? "Unknown company"}</span>
        <span aria-hidden>·</span>
        <CompetitionBadge score={typeof comp === "number" ? comp : null} />
      </div>
      <p className="small muted" style={{ margin: "0 0 4px" }}>
        {[p.location, p.posted_at ?? p.first_seen_at ? `Posted ${ago(p.posted_at ?? p.first_seen_at)}` : null]
          .filter(Boolean)
          .join(" · ") || "Details on review page"}
      </p>
      {(r.role || typeof r.requirements === "number") && (
        <p className="small" style={{ margin: "8px 0 0" }}>
          <span className="muted">Why you&apos;re competitive:</span>{" "}
          {[r.role ? `strong ${r.role} overlap` : null, typeof r.requirements === "number" ? `${r.requirements} requirements covered` : null]
            .filter(Boolean)
            .join(" · ")}
        </p>
      )}
      {pct !== null && (
        <div className="readybar" aria-label={`Opportunity score ${pct} of 100`}>
          <span className="small muted">Opportunity</span>
          <div className="fittrack">
            <div className="fitfill" style={{ width: `${pct}%` }} />
          </div>
          <em>{pct}/100</em>
        </div>
      )}
      {why.length > 0 && (
        <details className="small" style={{ marginTop: 8 }}>
          <summary className="muted">Why JobFlow showed this</summary>
          <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
            {why.slice(0, 5).map((w) => (
              <li key={w}>✓ {w}</li>
            ))}
          </ul>
        </details>
      )}
      <div className="row" style={{ marginTop: 10 }}>
        <a className="btn primary" href={`/review/${match.id}`} style={{ textDecoration: "none" }}>
          Review
        </a>
        <button className="btn" onClick={toggleSave}>
          {saved ? "Saved ✓" : "Save"}
        </button>
      </div>
    </article>
  );
}

/** Horizontal compact funnel — real counts only. */
export function FunnelStrip({ steps }: { steps: { label: string; value: number }[] }) {
  return (
    <div className="funnel-h" role="list" aria-label="Job search funnel">
      {steps.map((s, i) => (
        <div key={s.label} className="funnel-h-step" role="listitem">
          <div className="funnel-h-card">
            <span className="funnel-h-val">{s.value}</span>
            <span className="funnel-h-label">{s.label}</span>
          </div>
          {i < steps.length - 1 && (
            <span className="funnel-h-arrow" aria-hidden>
              →
            </span>
          )}
        </div>
      ))}
    </div>
  );
}
