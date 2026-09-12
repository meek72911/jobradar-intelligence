export function KpiCard({ label, value, delta }: { label: string; value: string; delta?: string }) {
  return (
    <div className="kpi">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {delta && <div className="delta">{delta}</div>}
    </div>
  );
}

export function CompetitionBadge({ score }: { score?: number | null }) {
  if (score == null) return <span className="badge">n/a</span>;
  const cls = score < 0.4 ? "badge low" : score < 0.7 ? "badge mid" : "badge";
  const tag = score < 0.4 ? "low competition" : score < 0.7 ? "medium" : "crowded";
  return <span className={cls}>{tag} · {score.toFixed(2)}</span>;
}

export function StatusPill({ status }: { status: string }) {
  return <span className="pill">{status}</span>;
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {hint && <p className="small">{hint}</p>}
    </div>
  );
}

export function HealthBanner({ stale }: { stale: string[] }) {
  if (stale.length === 0) return null;
  return <div className="error">Stale adapters (&gt;7d): {stale.join(", ")}. Check workers before trusting feed.</div>;
}
