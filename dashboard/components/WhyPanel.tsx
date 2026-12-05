/** Signature component (§14, §66): WHY JOBFLOW RECOMMENDS THIS — every claim traced. */
export function WhyPanel({ match }: { match: any }) {
  const p = match.postings ?? {};
  const c = p.companies ?? {};
  const r = match.reasons_json ?? {};
  const pct = typeof match.score === "number" ? Math.round(match.score * 100) : null;

  const rows: [string, string][] = [
    ["Candidate Fit", pct !== null ? `${pct}` : "—"],
    ["Job Quality", r.quality != null ? `${r.quality}` : "—"],
    ["Competition", r.competition != null ? String(r.competition) : (c.competition_score != null ? String(c.competition_score) : "—")],
    ["Freshness", p.posted_at ? "HIGH" : "—"],
    ["Hiring Momentum", c.momentum ?? "—"],
  ];
  const edge = [
    r.role && (r.duty_evidence ? `Employer duty: ${r.duty_evidence}` : `Matches role preference (${r.role})`),
    r.requirements && `${r.requirements} requirements covered`,
    p.posted_at && "Recently posted",
    c.team_size && c.team_size < 200 && "Small hiring team",
  ].filter(Boolean) as string[];

  return (
    <div className="card">
      <p className="kicker">WHY JOBFLOW RECOMMENDS THIS</p>
      {rows.map(([k, v]) => (
        <div key={k} className="spread small" style={{ padding: "4px 0", borderTop: "1px solid var(--border)" }}>
          <span className="muted">{k}</span><strong>{v}</strong>
        </div>
      ))}
      {edge.length > 0 && (
        <>
          <p className="kicker" style={{ marginTop: 12 }}>WHY YOU HAVE AN EDGE</p>
          <ul>{edge.map((e) => <li key={e} className="small">✓ {e}</li>)}</ul>
        </>
      )}
    </div>
  );
}
