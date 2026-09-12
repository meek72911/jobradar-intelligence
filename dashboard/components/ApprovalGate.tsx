"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../lib/supabaseClient";
import { ResumeDiff } from "./ResumeDiff";

export function ApprovalGate({ matchId }: { matchId: string }) {
  const [diff, setDiff] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [submitState, setSubmitState] = useState<"idle" | "running" | "failed" | "done">("idle");
  const [variantKey, setVariantKey] = useState("");
  const [variantMsg, setVariantMsg] = useState("");

  const saveVariant = async () => {
    const key = variantKey.trim().toLowerCase().replace(/[^a-z0-9_]/g, "_").slice(0, 40);
    if (!key) { setVariantMsg("Name the variant first (letters, digits, _)."); return; }
    const uid = await currentUserId();
    if (!uid) { setVariantMsg("Sign in first."); return; }
    setVariantMsg("Saving…");
    try {
      const r = await apiFetch(`/resumes/${uid}/from-tailored`, {
        method: "POST", body: JSON.stringify({ match_id: matchId, variant_key: key }),
      });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail ?? "save failed");
      setVariantMsg(`Saved as variant "${j.variant_key}" v${j.version}.`);
    } catch (e: any) { setVariantMsg(e.message ?? "Save failed."); }
  };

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

  // Approve & Submit: approve first, then Playwright submit, then receipt.
  // Failure surfaces with Retry — never silently marked Submitted.
  const submitNow = async () => {
    setBusy(true); setErr(""); setSubmitState("running");
    try {
      const a = await apiFetch(`/approvals/${matchId}/approve`, {
        method: "POST", body: JSON.stringify({ resume_version: 1, answers: {} }),
      });
      if (!a.ok) throw new Error("approve step failed: " + a.status);
      const app = await a.json();
      const s = await apiFetch(`/applications/${app.id}/submit`, { method: "POST", body: "{}" });
      const j = await s.json().catch(() => ({}));
      if (!s.ok || j.ok !== true) {
        throw new Error("SUBMIT_FAILED: " + (j.detail ?? JSON.stringify(j.attempts ?? j).slice(0, 300)));
      }
      setSubmitState("done");
    } catch (e: any) {
      setSubmitState("failed");
      setErr(e.message?.startsWith("SUBMIT_FAILED") ? e.message : "SUBMIT_FAILED: " + (e.message || "submit failed"));
    } finally { setBusy(false); }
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
      {err && !err.startsWith("SUBMIT_FAILED:") && <div className="error" style={{ marginTop: 12 }}>{err}</div>}
      <div className="card" style={{ marginTop: 12 }}>
        <ResumeDiff diff={diff} />
        {diff?.cover_letter && (
          <>
            <h3>Cover letter (generated only because this role requires one)</h3>
            <p className="small" style={{ whiteSpace: "pre-wrap" }}>{diff.cover_letter}</p>
          </>
        )}
      </div>
      {submitState === "running" && (
        <div className="card" style={{ marginTop: 12 }}>
          <strong>APPLICATION RUNNING</strong>
          <p className="small muted">Opening application → Filling details → Uploading resume → Final submission → Receipt. No animation theater — each step is a verified adapter stage.</p>
        </div>
      )}
      {submitState === "failed" && (
        <div className="error" style={{ marginTop: 12 }}>
          <strong>APPLICATION COULD NOT BE COMPLETED</strong>
          <p className="small">{err.replace("SUBMIT_FAILED: ", "")}</p>
          <div className="row">
            <button className="btn primary" onClick={submitNow} disabled={busy}>Retry</button>
          </div>
          <p className="small muted">Never marked Submitted unless success was actually verified.</p>
        </div>
      )}
      {submitState === "done" && (
        <div className="card" style={{ marginTop: 12 }}>
          <strong>✓ Submitted successfully</strong>
          <p className="small muted">Receipt logged with timestamp, answers, resume version and attempt history. See Tracker.</p>
        </div>
      )}
      <div className="card" style={{ marginTop: 12 }}>
        <strong>Role-specific variant</strong>
        <p className="small muted">Snapshot this tailored diff as a reusable variant (no new AI call — already gate-passed).</p>
        <div className="row">
          <input value={variantKey} onChange={(e) => setVariantKey(e.target.value)} placeholder="e.g. frontend_acme" aria-label="Variant name" style={{ flex: 1 }} />
          <button className="btn" onClick={saveVariant} disabled={busy || !diff}>Save as variant</button>
        </div>
        {variantMsg && <p className="small muted">{variantMsg}</p>}
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        <button className="btn primary glow-orange" onClick={() => decide("approve")} disabled={busy}>Approve (manual submit)</button>
        <button className="btn" onClick={submitNow} disabled={busy || submitState === "running"}>
          {submitState === "running" ? "Submitting…" : "Approve & Submit"}
        </button>
        <button className="btn danger" onClick={() => decide("reject")} disabled={busy}>Reject</button>
      </div>
      <p className="muted small">No autonomous-skip option. Nothing submits until you approve — the button above is the only submit path.</p>
    </div>
  );
}
