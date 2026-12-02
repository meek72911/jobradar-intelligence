"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../lib/supabaseClient";
import { ResumeDiff } from "./ResumeDiff";

const tailoringEnabled = process.env.NEXT_PUBLIC_ENABLE_TAILORING !== "false";
const automatedSubmitEnabled = process.env.NEXT_PUBLIC_ENABLE_AUTOMATED_SUBMIT === "true";

function officialUrl(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return (url.protocol === "https:" || url.protocol === "http:") && !url.username && !url.password
      ? url.href : null;
  } catch {
    return null;
  }
}

async function responseError(response: Response, message: string): Promise<Error> {
  const body = await response.json().catch(() => null);
  return new Error(typeof body?.detail === "string" ? body.detail : `${message} (${response.status})`);
}

export function ApprovalGate({ matchId, postingId, postingUrl, matchStatus, expired }: {
  matchId: string;
  postingId: string;
  postingUrl: string | null;
  matchStatus: string;
  expired: boolean;
}) {
  const [diff, setDiff] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [applicationId, setApplicationId] = useState<string | null>(null);
  const [lookup, setLookup] = useState<"ready" | "loading" | "failed">(
    matchStatus === "approved" ? "loading" : "ready",
  );
  const [lookupAttempt, setLookupAttempt] = useState(0);
  const [recorded, setRecorded] = useState(matchStatus === "applied");
  const [rejected, setRejected] = useState(false);
  const [submitState, setSubmitState] = useState<"idle" | "running" | "failed" | "done">("idle");
  const [variantKey, setVariantKey] = useState("");
  const [variantMsg, setVariantMsg] = useState("");
  const applied = recorded || submitState === "done";
  const applyUrl = officialUrl(postingUrl);
  const canDecide = !expired && !applied && !applicationId && lookup === "ready";

  useEffect(() => {
    if (matchStatus !== "approved") return;
    let active = true;
    const restoreApproval = async () => {
      try {
        const uid = await currentUserId();
        if (!uid) throw new Error("Sign in to load the approved application.");
        const response = await apiFetch(`/applications/${encodeURIComponent(uid)}?status=approved`);
        if (!response.ok) throw await responseError(response, "Couldn’t load the approved application");
        const rows: { id: string; posting_id: string }[] = await response.json();
        const existing = rows.find((row) => row.posting_id === postingId);
        if (active) {
          setApplicationId(existing?.id ?? null);
          setLookup("ready");
        }
      } catch {
        if (active) setLookup("failed");
      }
    };
    void restoreApproval();
    return () => { active = false; };
  }, [lookupAttempt, matchStatus, postingId]);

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
    if (!tailoringEnabled) return;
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

  const approveApplication = async (): Promise<string> => {
    if (applicationId) return applicationId;
    const response = await apiFetch(`/approvals/${matchId}/approve`, {
      method: "POST",
      body: JSON.stringify({ resume_version: 1, answers: {} }),
    });
    if (!response.ok) throw await responseError(response, "Approval failed");
    const application = await response.json();
    if (typeof application.id !== "string" || !application.id) {
      throw new Error("Approval returned no application ID.");
    }
    setApplicationId(application.id);
    return application.id;
  };

  const decide = async (path: "approve" | "reject") => {
    if (busy || !canDecide) return;
    setBusy(true); setErr("");
    try {
      if (path === "approve") {
        await approveApplication();
        setRejected(false);
      } else {
        const response = await apiFetch(`/approvals/${matchId}/reject`, { method: "POST" });
        if (!response.ok) throw await responseError(response, "Rejection failed");
        setRejected(true);
      }
    } catch (e) { setErr(e instanceof Error ? e.message : "Decision failed."); }
    finally { setBusy(false); }
  };

  const recordApplied = async () => {
    if (!applicationId || busy || applied) return;
    setBusy(true); setErr("");
    try {
      const response = await apiFetch(`/applications/${applicationId}/receipt`, {
        method: "POST", body: "{}",
      });
      if (!response.ok) throw await responseError(response, "Couldn’t record the application");
      setRecorded(true);
    } catch (e) { setErr(e instanceof Error ? e.message : "Couldn’t record the application. Try again."); }
    finally { setBusy(false); }
  };

  // Approve & Submit: approve first, then Playwright submit, then receipt.
  // Failure surfaces with Retry — never silently marked Submitted.
  const submitNow = async () => {
    if (!automatedSubmitEnabled || expired || busy || applied || lookup !== "ready") return;
    setBusy(true); setErr(""); setSubmitState("running");
    try {
      const id = await approveApplication();
      const s = await apiFetch(`/applications/${id}/submit`, { method: "POST", body: "{}" });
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
      if (e.defaultPrevented || e.repeat || e.altKey || e.ctrlKey || e.metaKey || !canDecide) return;
      if (e.target instanceof HTMLElement &&
          (e.target.isContentEditable || e.target.closest("input, textarea, select, button, a"))) return;
      if (e.key === "a" || e.key === "A") decide("approve");
      if (e.key === "r" || e.key === "R") decide("reject");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  return (
    <div>
      <div className="row">
        {tailoringEnabled && <button className="btn" onClick={tailor} disabled={busy}>Run tailoring (facts-only)</button>}
        {canDecide && <span className="muted small">Keys: A approve · R reject</span>}
      </div>
      {err && !err.startsWith("SUBMIT_FAILED:") && <div role="alert" className="error" style={{ marginTop: 12 }}>{err}</div>}
      {!tailoringEnabled && <p className="small muted">AI tailoring is off. Review the role here, then apply on the employer’s site using your own resume.</p>}
      {tailoringEnabled && <div className="card" style={{ marginTop: 12 }}>
        <ResumeDiff diff={diff} />
        {diff?.cover_letter && (
          <>
            <h3>Cover letter (generated only because this role requires one)</h3>
            <p className="small" style={{ whiteSpace: "pre-wrap" }}>{diff.cover_letter}</p>
          </>
        )}
      </div>}
      {automatedSubmitEnabled && submitState === "running" && (
        <div className="card" style={{ marginTop: 12 }}>
          <strong>APPLICATION RUNNING</strong>
          <p className="small muted">Opening application → Filling details → Uploading resume → Final submission → Receipt. No animation theater — each step is a verified adapter stage.</p>
        </div>
      )}
      {automatedSubmitEnabled && submitState === "failed" && !recorded && (
        <div role="alert" className="error" style={{ marginTop: 12 }}>
          <strong>APPLICATION COULD NOT BE COMPLETED</strong>
          <p className="small">{err.replace("SUBMIT_FAILED: ", "")}</p>
          <div className="row">
            <button className="btn primary" onClick={submitNow} disabled={busy || expired}>Retry</button>
          </div>
          <p className="small muted">Never marked Submitted unless success was actually verified.</p>
        </div>
      )}
      {automatedSubmitEnabled && submitState === "done" && (
        <div role="status" className="card" style={{ marginTop: 12 }}>
          <strong>✓ Submitted successfully</strong>
          <p className="small muted">Receipt logged with timestamp, answers, resume version and attempt history. See Tracker.</p>
        </div>
      )}
      {tailoringEnabled && <div className="card" style={{ marginTop: 12 }}>
        <strong>Role-specific variant</strong>
        <p className="small muted">Snapshot this tailored diff as a reusable variant (no new AI call — already gate-passed).</p>
        <div className="row">
          <input value={variantKey} onChange={(e) => setVariantKey(e.target.value)} placeholder="e.g. frontend_acme" aria-label="Variant name" style={{ flex: 1 }} />
          <button className="btn" onClick={saveVariant} disabled={busy || !diff}>Save as variant</button>
        </div>
        {variantMsg && <p className="small muted">{variantMsg}</p>}
      </div>}
      {lookup === "loading" && <p role="status" className="muted small">Loading approved application…</p>}
      {lookup === "failed" && (
        <div role="alert" className="error" style={{ marginTop: 12 }}>
          Couldn’t load the approved application.{" "}
          <button className="btn" onClick={() => { setLookup("loading"); setLookupAttempt((n) => n + 1); }}>Retry</button>
        </div>
      )}
      {expired && <p className="muted small">This posting is closed.</p>}
      {rejected && <p role="status" className="muted small">Application rejected.</p>}
      {canDecide && (
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn primary" onClick={() => decide("approve")} disabled={busy}>Approve for manual application</button>
          {automatedSubmitEnabled && submitState !== "failed" && (
            <button className="btn" onClick={submitNow} disabled={busy}>Approve &amp; Submit</button>
          )}
          <button className="btn danger" onClick={() => decide("reject")} disabled={busy}>Reject</button>
        </div>
      )}
      {applicationId && !applied && (
        <div className="card" style={{ marginTop: 12 }}>
          <strong>Application approved</strong>
          <p className="muted small">After you submit on the employer’s site, record the application in JobRadar.</p>
          <div className="row">
            {applyUrl && !expired && (
              <a className="btn" href={applyUrl} target="_blank" rel="noopener noreferrer">Open official application</a>
            )}
            <button className="btn primary" onClick={recordApplied} disabled={busy}>Record as applied</button>
            {automatedSubmitEnabled && !expired && submitState === "idle" && (
              <button className="btn" onClick={submitNow} disabled={busy}>Submit automatically</button>
            )}
          </div>
          {!applyUrl && !expired && <p className="muted small">No application link is available.</p>}
        </div>
      )}
      {recorded && (
        <p role="status" className="small">Application recorded. <a href="/tracker">View tracker</a></p>
      )}
    </div>
  );
}
