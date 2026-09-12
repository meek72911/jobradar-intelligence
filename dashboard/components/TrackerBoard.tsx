import { StatusPill } from "./ui";

const COLS = ["Applied", "Interviewing", "Offer", "Rejected/Ghosted"];

const FUNNEL_STEPS: [string, string][] = [
  ["matches", "Strong matches"],
  ["tailored", "Tailored"],
  ["approved", "Approved"],
  ["submitted", "Submitted"],
  ["interviews", "Interviews"],
  ["offers", "Offer"],
];

export function TrackerBoard({ rows, funnel }: { rows: any[]; funnel?: any }) {
  const by = (s: string) => rows.filter((r) =>
    (r.status ?? (r.method === "manual" ? "Applied" : "Applied")).toLowerCase().startsWith(s.toLowerCase().slice(0, 5)));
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
      {rows.length === 0 && (
        <div className="empty"><strong>No receipts yet.</strong><p className="small">Approve in review, submit manually, then log receipt.</p></div>
      )}
      {COLS.map((c) => (
        <div key={c} className="card">
          <div className="spread"><strong>{c}</strong><StatusPill status={String(by(c).length)} /></div>
          {by(c).map((r) => (
            <div key={r.id} className="small muted" style={{ padding: "6px 0", borderTop: "1px solid var(--border)" }}>
              {r.applications?.postings?.title ?? "role"} — {r.method} — {r.submitted_at ? new Date(r.submitted_at).toLocaleString() : ""}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
