"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

const FILTERS = ["All", "Draft", "Ready", "Approved", "Submitted", "Interview", "Offer", "Rejected", "Ghosted"];

export default function Applications() {
  const [rows, setRows] = useState<any[]>([]);
  const [f, setF] = useState("All");

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) return;
      apiFetch(`/applications/${uid}`)
        .then((r) => (r.ok ? r.json() : []))
        .then(setRows)
        .catch(() => {});
    });
  }, []);

  const shown = f === "All" ? rows : rows.filter((a) => {
    const s = `${a.approval_state}`.toLowerCase();
    return s.includes(f.toLowerCase()) || (f === "Ready" && s === "approved");
  });

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Applications</h1>
      <div className="chips">
        {FILTERS.map((x) => (
          <button key={x} className={`chipbtn${f === x ? " on" : ""}`} onClick={() => setF(x)}>{x}</button>
        ))}
      </div>
      {shown.length === 0 && <div className="empty"><strong>Nothing here.</strong><p className="small">Approved applications appear here with full history.</p></div>}
      {shown.map((a) => (
        <div key={a.id} className="card">
          <div className="spread">
            <strong>{a.postings?.title ?? "Application"}</strong>
            <span className="pill">{a.approval_state}</span>
          </div>
          <p className="small muted">{a.postings?.companies?.name ?? ""} · resume v{a.resume_version}</p>
        </div>
      ))}
    </div>
  );
}
