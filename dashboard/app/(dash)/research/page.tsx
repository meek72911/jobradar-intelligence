import { KpiCard } from "../../../components/ui";

const MODES = [
  ["rules", "Deterministic rules — $0, instant"],
  ["fast", "4-advisor fast council"],
  ["full", "6-advisor full council + blind review"],
];

export default function Research() {
  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Research <span className="muted small">separate from normal UI — engineering view</span></h1>
      <div className="kpis">
        <KpiCard label="Golden evals" value="8/8" delta="enforced by test" />
        <KpiCard label="Advisors" value="6" delta="scout·verify·intel·comp·match·opp" />
        <KpiCard label="Fixture E2E" value="4/4" delta="real Chromium" />
        <KpiCard label="Fabrications" value="0" delta="zero tolerance" />
      </div>
      <div className="card">
        <strong>Council modes (complexity-routed, budgeted)</strong>
        {MODES.map(([m, d]) => (
          <div key={m} className="small" style={{ padding: "6px 0", borderTop: "1px solid var(--border)" }}>
            <strong>{m}</strong> <span className="muted">— {d}</span>
          </div>
        ))}
        <p className="small muted">Verdicts persist with agreement, clashes, blind spots, confidence and dissent. Dissent is never hidden. Full councils are capped per day; obvious cases cost nothing.</p>
      </div>
      <div className="card">
        <strong>Submission proof</strong>
        <p className="small muted">Every adapter run is measured: success, latency, attempts, confirmation, receipt-shaped output. Latest report: research/evals/ats_validation.md. Live boards: research/evals/ats_live_boards.md</p>
      </div>
    </div>
  );
}
