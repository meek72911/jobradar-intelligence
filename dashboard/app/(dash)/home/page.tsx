"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

export default function Home() {
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    currentUserId().then(async (uid) => {
      if (!uid) return;
      const [brief, funnel] = await Promise.all([
        apiFetch(`/brief/${uid}`).then((r) => (r.ok ? r.json() : null)).catch(() => null),
        apiFetch(`/metrics/funnel/${uid}`).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      ]);
      setData({ brief, funnel });
    });
  }, []);

  if (!data) return <div className="skel" style={{ height: 120 }} />;
  const { brief, funnel } = data;
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>{greet}</h1>
      {brief && (
        <p className="muted">
          {brief.low_competition} low-competition of {brief.matched} matches ·{" "}
          {brief.high_opportunity} high-opportunity today
        </p>
      )}
      <div className="kpis">
        <div className="kpi"><div className="label">Ready for review</div><div className="value">{brief?.top?.length ?? 0}</div></div>
        <div className="kpi"><div className="label">Submitted</div><div className="value">{funnel?.submitted ?? 0}</div></div>
        <div className="kpi"><div className="label">Interviews</div><div className="value">{funnel?.interviews ?? 0}</div></div>
        <div className="kpi"><div className="label">Invites / 100</div><div className="value">{funnel?.invites_per_100 ?? 0}</div></div>
      </div>
      <div className="row">
        <a className="btn primary" href="/swipe" style={{ textDecoration: "none" }}>Start swiping →</a>
        <a className="btn" href="/approvals" style={{ textDecoration: "none" }}>Approvals</a>
        <a className="btn" href="/inbox" style={{ textDecoration: "none" }}>Inbox</a>
      </div>
    </div>
  );
}
