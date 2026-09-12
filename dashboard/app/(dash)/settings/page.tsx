export default function Settings() {
  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Settings</h1>
      <div className="cols">
        <div className="card">
          <strong>Profile</strong>
          <p className="muted small">Target roles, locations, seniority. Stored per-user (`profiles`, RLS-isolated).</p>
        </div>
        <div className="card">
          <strong>Resume variants</strong>
          <p className="muted small">base · ai_automation · finance_adjacent. Tailoring uses only source-resume facts.</p>
        </div>
      </div>
      <div className="card">
        <strong>Access</strong>
        <p className="muted small">Phase 5: invite-only users, isolated by user_id. No billing yet.</p>
      </div>
    </div>
  );
}
