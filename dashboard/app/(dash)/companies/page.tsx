"use client";
import { useEffect, useMemo, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

export default function Companies() {
  const [rows, setRows] = useState<any[]>([]);
  const [q, setQ] = useState("");

  const load = () => {
    apiFetch(`/companies`).then((r) => (r.ok ? r.json() : [])).then(setRows).catch(() => {});
  };
  useEffect(load, []);

  const toggle = async (c: any) => {
    const uid = await currentUserId();
    if (!uid) return;
    if (c.watched) {
      await apiFetch(`/watchlist/${uid}/${c.id}`, { method: "DELETE" }).catch(() => null);
    } else {
      await apiFetch(`/watchlist/${uid}`, { method: "POST", body: JSON.stringify({ company_id: c.id }) }).catch(() => null);
    }
    load();
  };

  const shown = useMemo(() => {
    const s = q.toLowerCase();
    return s ? rows.filter((c) => (c.name ?? "").toLowerCase().includes(s)) : rows;
  }, [rows, q]);

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Companies <span className="muted small">follow for new-role alerts</span></h1>
      <div className="row" style={{ marginBottom: 12 }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search companies…" aria-label="Search companies" style={{ flex: 1, maxWidth: 320 }} />
      </div>
      {shown.map((c) => (
        <div key={c.id} className="card">
          <div className="spread">
            <strong>{c.name}</strong>
            <button className="btn" onClick={() => toggle(c)}>{c.watched ? "Following ✓" : "Follow"}</button>
          </div>
          <p className="small muted">
            {c.open_roles ?? 0} active roles · team {c.team_size ?? "?"} · {c.ats_type}
          </p>
        </div>
      ))}
      {shown.length === 0 && <div className="empty"><strong>No companies yet.</strong><p className="small">Sourcing populates this list.</p></div>}
    </div>
  );
}
