"use client";

import { useState } from "react";
import { apiFetch } from "../lib/supabaseClient";
import { StatusPill } from "./ui";

const OUTCOMES = {
  applied: "Applied",
  interviewing: "Interviewing",
  offer: "Offer",
  rejected: "Rejected",
  ghosted: "Ghosted",
} as const;
type Outcome = keyof typeof OUTCOMES;

const COLS: { label: string; outcomes: Outcome[] }[] = [
  { label: "Applied", outcomes: ["applied"] },
  { label: "Interviewing", outcomes: ["interviewing"] },
  { label: "Offer", outcomes: ["offer"] },
  { label: "Rejected/Ghosted", outcomes: ["rejected", "ghosted"] },
];

type TrackerApplication = {
  id: string;
  approval_state: string;
  outcome?: Outcome | null;
  postings?: { title?: string | null } | null;
};

type TrackerReceipt = {
  method?: string;
  fields_json?: { ok?: boolean | null } | null;
  submitted_at?: string;
  applications?: TrackerApplication | null;
};

const FUNNEL_STEPS: [string, string][] = [
  ["matches", "Strong matches"],
  ["tailored", "Tailored"],
  ["approved", "Approved"],
  ["submitted", "Submitted"],
  ["interviews", "Interviews"],
  ["offers", "Offer"],
];

export function TrackerBoard({ rows, funnel }: { rows: TrackerReceipt[]; funnel?: any }) {
  const [outcomes, setOutcomes] = useState<Record<string, Outcome>>({});
  const [saving, setSaving] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const submitted = new Map<string, TrackerReceipt & { applications: TrackerApplication }>();

  for (const row of rows) {
    const application = row.applications;
    const ok = row.fields_json?.ok;
    const successful = ok === undefined ? row.method === "manual" : ok === true;
    if (successful && application?.approval_state === "approved" && !submitted.has(application.id)) {
      submitted.set(application.id, { ...row, applications: application });
    }
  }

  async function saveOutcome(application: TrackerApplication, outcome: Outcome) {
    setSaving(application.id);
    setError("");
    setNotice("");
    try {
      const response = await apiFetch(`/applications/${encodeURIComponent(application.id)}/outcome`, {
        method: "PATCH",
        body: JSON.stringify({ outcome }),
      });
      if (!response.ok) throw new Error("Outcome update failed");
      setOutcomes((current) => ({ ...current, [application.id]: outcome }));
      setNotice(`Outcome saved: ${OUTCOMES[outcome]}.`);
    } catch {
      setError("Could not save the outcome. Select it again to retry.");
    } finally {
      setSaving(null);
    }
  }

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Tracker</h1>
      {funnel && (
        <>
          <div className="funnel">
            {FUNNEL_STEPS.map(([k, label], i) => (
              <div key={k}>
                <div className="fstep"><span>{label}</span><strong>{funnel[k] ?? 0}</strong></div>
                {i < FUNNEL_STEPS.length - 1 && <div className="farrow">↓</div>}
              </div>
            ))}
          </div>
          <div className="kpis">
            <div className="kpi"><div className="label">Invites / 100 apps</div><div className="value">{funnel.invites_per_100}</div></div>
            <div className="kpi"><div className="label">Submission success</div><div className="value">{funnel.submission_success}%</div></div>
            <div className="kpi"><div className="label">Offers</div><div className="value">{funnel.offers}</div></div>
            <div className="kpi"><div className="label">Response rate</div><div className="value">{funnel.submitted ? Math.round(100 * (funnel.interviews + funnel.offers) / funnel.submitted) : 0}%</div></div>
          </div>
        </>
      )}
      {submitted.size === 0 && (
        <div className="empty"><strong>No submitted applications yet.</strong><p className="small">Approve in review, submit manually, then log receipt.</p></div>
      )}
      {error && <div className="error" role="alert">{error}</div>}
      {notice && <p className="small" role="status">{notice}</p>}
      {COLS.map((column) => {
        const items = Array.from(submitted.values()).filter(({ applications }) =>
          column.outcomes.includes(outcomes[applications.id] ?? applications.outcome ?? "applied"));
        return (
          <div key={column.label} className="card">
            <div className="spread"><strong>{column.label}</strong><StatusPill status={String(items.length)} /></div>
            {items.map(({ applications, method, submitted_at }) => {
              const title = applications.postings?.title ?? "Role";
              return (
                <div key={applications.id} className="row small" style={{ padding: "8px 0", borderTop: "1px solid var(--border)" }}>
                  <div style={{ flex: "1 1 160px", minWidth: 0, overflowWrap: "anywhere" }}>
                    <strong>{title}</strong>
                    <div className="muted">
                      {method}{submitted_at ? ` · ${new Date(submitted_at).toLocaleString()}` : ""}
                    </div>
                  </div>
                  <select
                    aria-label={`Outcome for ${title}`}
                    value={outcomes[applications.id] ?? applications.outcome ?? "applied"}
                    disabled={saving !== null}
                    onChange={(event) => void saveOutcome(applications, event.target.value as Outcome)}
                    style={{ background: "var(--surface-2)", color: "var(--text)", border: "1px solid var(--border)", borderRadius: "var(--radius-sm)", padding: "8px", font: "inherit" }}
                  >
                    {(Object.keys(OUTCOMES) as Outcome[]).map((key) => <option key={key} value={key}>{OUTCOMES[key]}</option>)}
                  </select>
                  {saving === applications.id && <span className="muted" role="status">Saving…</span>}
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
