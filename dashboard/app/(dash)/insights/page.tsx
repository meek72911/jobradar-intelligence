"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

export default function Insights() {
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) return;
      Promise.all([
        apiFetch(`/analytics/${uid}`).then((r) => (r.ok ? r.json() : null)).catch(() => null),
        apiFetch(`/metrics/funnel/${uid}`).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      ]).then(([a, f]) => setData({ a, f }));
    });
  }, []);

  if (!data) return <div className="skel" style={{ height: 120 }} />;
  const { a, f } = data;

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Insights <span className="muted small">only patterns supported by your data</span></h1>
      <div className="kpis">
        <div className="kpi"><div className="label">Applications</div><div className="value">{f?.submitted ?? 0}</div></div>
        <div className="kpi"><div className="label">Interviews</div><div className="value">{f?.interviews ?? 0}</div></div>
        <div className="kpi"><div className="label">Offers</div><div className="value">{f?.offers ?? 0}</div></div>
        <div className="kpi"><div className="label">Invites / 100</div><div className="value">{f?.invites_per_100 ?? 0}</div></div>
      </div>
      <div className="card">
        <strong>What is actually working</strong>
        {!a?.personal?.best?.role && <p className="muted small">Not enough outcomes yet — patterns appear after interviews land.</p>}
        {a?.personal?.best && Object.entries(a.personal.best).map(([k, v]: any) => (
          v ? <p key={k} className="small">Best {k}: <strong>{v.value}</strong> ({v.rate * 100}% over {v.n})</p> : null
        ))}
      </div>
      <div className="card">
        <strong>Source intelligence</strong>
        {(a?.sources ?? []).length === 0 && <p className="muted small">No source outcomes yet.</p>}
        {(a?.sources ?? []).map((s: any) => (
          <div key={s.source} className="small" style={{ padding: "6px 0", borderTop: "1px solid var(--border)" }}>
            <strong>{s.source}</strong> — {s.applied} applied · {s.interviews} interviews ({s.interview_rate * 100}%)
          </div>
        ))}
      </div>
    </div>
  );
}
