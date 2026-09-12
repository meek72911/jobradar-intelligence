"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

const CATS = ["All", "Recruiters", "Applications", "Interviews", "Rejections", "Verification"];
const DOT: Record<string, string> = {
  Interviewing: "#16a34a", Offer: "#16a34a", Applied: "#eab308",
  Verification: "#eab308", "Rejected/Ghosted": "#ef4444",
};

export default function Inbox() {
  const [rows, setRows] = useState<any[]>([]);
  const [cat, setCat] = useState("All");

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) return;
      apiFetch(`/inbox/${uid}${cat === "All" ? "" : `?category=${encodeURIComponent(cat)}`}`)
        .then((r) => (r.ok ? r.json() : []))
        .then(setRows)
        .catch(() => {});
    });
  }, [cat]);

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Inbox <span className="muted small">job mail only — suggestions, never auto-applied</span></h1>
      <div className="chips">
        {CATS.map((c) => (
          <button key={c} className={`chipbtn${cat === c ? " on" : ""}`} onClick={() => setCat(c)}>{c}</button>
        ))}
      </div>
      {rows.length === 0 && <div className="empty"><strong>No messages.</strong><p className="small">Recruiter replies, confirmations and verification mails land here once email is connected.</p></div>}
      {rows.map((m: any) => (
        <div key={m.id} className="card">
          <div className="row">
            <span className="livedot" style={{ background: DOT[m.parsed_status] ?? "#9aa0b2" }} />
            <strong>{m.parsed_status}</strong>
            <span className="muted small">{m.source_email}</span>
          </div>
          <p className="small muted">{m.raw_snippet}</p>
        </div>
      ))}
    </div>
  );
}
