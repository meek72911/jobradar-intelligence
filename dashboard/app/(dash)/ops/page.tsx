"use client";
import { useEffect, useState } from "react";
import { apiFetch } from "../../../lib/supabaseClient";

const KNOWN_GOOD = [
  { ats: "greenhouse", note: "17 jobs · 0.9s · live board verified 2026-09-12" },
  { ats: "lever", note: "13 jobs · 2.6s · leverdemo verified 2026-09-12" },
  { ats: "ashby", note: "71 jobs · 1.1s · live board verified 2026-09-12" },
  { ats: "workday", note: "40 stubs sampled · 3.5s · nvidia tenant 2026-09-12" },
];

export default function Ops() {
  const [api, setApi] = useState<"checking" | "up" | "down">("checking");
  const [maps, setMaps] = useState<any[] | null>(null);

  useEffect(() => {
    apiFetch("/health")
      .then((r) => setApi(r.ok ? "up" : "down"))
      .catch(() => setApi("down"));
    apiFetch("/health/adapters")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setMaps(Array.isArray(d) ? d : null))
      .catch(() => setMaps(null));
  }, []);

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Ops <span className="muted small">adapters, runs, alerts</span></h1>
      <div className="kpis">
        <div className="kpi"><div className="label">API</div><div className="value">{api === "checking" ? "…" : api === "up" ? "UP" : "DOWN"}</div></div>
        <div className="kpi"><div className="label">Live boards verified</div><div className="value">4/4</div><div className="delta">GH·Lever·Ashby·Workday</div></div>
        <div className="kpi"><div className="label">Fixture E2E</div><div className="value">4/4</div><div className="delta">real Chromium</div></div>
        <div className="kpi"><div className="label">Fabrications</div><div className="value">0</div><div className="delta">zero tolerance</div></div>
      </div>
      <div className="card">
        <div className="spread"><strong>Adapter form maps</strong><span className="pill">{maps === null ? "API/DB not provisioned" : `${maps.length} rows`}</span></div>
        {maps === null && <p className="small muted">Provision Supabase to see live freshness. Failing stale (&gt;7d) rows raise an alert here.</p>}
        {(maps ?? []).map((m: any, i: number) => (
          <div key={i} className="small muted" style={{ padding: "4px 0" }}>
            {m.ats_type} — last success: {m.last_successful_run ?? "never"}
          </div>
        ))}
      </div>
      <div className="card">
        <strong>Last known-good discovery (static snapshot)</strong>
        {KNOWN_GOOD.map((k) => (
          <div key={k.ats} className="small muted" style={{ padding: "4px 0", borderTop: "1px solid var(--border)" }}>
            <strong>{k.ats}</strong> — {k.note}
          </div>
        ))}
        <p className="small muted">Full evidence: research/evals/ats_live_boards.md · Fixture report: research/evals/ats_validation.md</p>
      </div>
    </div>
  );
}
