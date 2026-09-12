"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";
import { TrackerBoard } from "../../../components/TrackerBoard";

export default function Tracker() {
  const [rows, setRows] = useState<any[]>([]);
  const [funnel, setFunnel] = useState<any>(null);
  const [state, setState] = useState<"idle" | "loading" | "error" | "ready">("idle");

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) return;
      setState("loading");
      Promise.all([
        apiFetch(`/tracker/${uid}`).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); }),
        apiFetch(`/metrics/funnel/${uid}`).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      ])
        .then(([d, f]) => { setRows(d); setFunnel(f); setState("ready"); })
        .catch(() => setState("error"));
    });
  }, []);

  if (state === "idle") return <div className="empty"><strong>Sign in first</strong></div>;
  if (state === "loading") return <><div className="skel" style={{ height: 84, marginBottom: 12 }} /><div className="skel" style={{ height: 84 }} /></>;
  if (state === "error") return <div className="error">Tracker failed. <button className="btn" onClick={() => location.reload()}>Retry</button></div>;
  return <TrackerBoard rows={rows} funnel={funnel} />;
}
