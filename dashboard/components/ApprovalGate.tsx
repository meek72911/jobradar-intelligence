"use client";
import { useEffect, useState } from "react";
import { apiFetch } from "../lib/supabaseClient";
import { ResumeDiff } from "./ResumeDiff";

export function ApprovalGate({ matchId }: { matchId: string }) {
  const [diff, setDiff] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  // Lane E instant diff: a pre-tailored diff (Lane B worker) renders with zero LLM wait.
  useEffect(() => {
    apiFetch(`/matches/${matchId}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((m) => { if (m?.tailored_diff_json) setDiff(m.tailored_diff_json); })
      .catch(() => {});
  }, [matchId]);

  const tailor = async () => {
    setBusy(true); setErr("");
    try {
      const r = await apiFetch(`/tailoring/run/${matchId}`, { method: "POST" });
      if (r.status === 422) { const j = await r.json(); throw new Error("blocked: " + JSON.stringify(j.detail)); }
      if (!r.ok) throw new Error(String(r.status));
      setDiff(await r.json());
    } catch (e: any) { setErr(e.message || "Tailoring failed."); } finally { setBusy(false); }
  };

  const decide = async (path: "approve" | "reject") => {
    setBusy(true); setErr("");
    try {
      const r = await apiFetch(`/approvals/${matchId}/${path}`, {
        method: "POST",
        body: JSON.stringify(path === "approve" ? { resume_version: 1, answers: {} } : {}),
      });
      if (!r.ok) throw new Error(String(r.status));
      alert(path === "approve" ? "Approved — submit manually, then log receipt." : "Rejected.");
    } catch { setErr("Decision failed."); } finally { setBusy(false); }
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "a" || e.key === "A") decide("approve");
      if (e.key === "r" || e.key === "R") decide("reject");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  return (
    <div>
      <div className="row">
        <button className="btn" onClick={tailor} disabled={busy}>Run tailoring (facts-only)</button>
        <span className="muted small">keys: A approve · R reject</span>
      </div>
      {err && <div className="error" style={{ marginTop: 12 }}>{err}</div>}
      <div className="card" style={{ marginTop: 12 }}><ResumeDiff diff={diff} /></div>
      <div className="row" style={{ marginTop: 12 }}>
        <button className="btn primary glow-orange" onClick={() => decide("approve")} disabled={busy}>Approve (manual submit)</button>
        <button className="btn danger" onClick={() => decide("reject")} disabled={busy}>Reject</button>
      </div>
      <p className="muted small">No autonomous-skip option. Phase 2 adds Playwright submit behind this same gate.</p>
    </div>
  );
}
