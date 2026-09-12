"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

const DEFAULTS = { discovery_on: true, auto_tailor_on: true, email_monitoring_on: false, notifications_on: true, draft_suggestions_on: true };
const LABELS: Record<string, [string, string]> = {
  discovery_on: ["Discovery", "Poll career pages for new roles on schedule."],
  auto_tailor_on: ["Auto-tailoring", "Prepare tailored diffs as matches arrive."],
  email_monitoring_on: ["Email monitoring", "Read job-related mail only. Never the rest of your mailbox."],
  notifications_on: ["Notifications", "High-value matches, submissions, replies."],
  draft_suggestions_on: ["Recruiter draft suggestions", "Draft-only replies you edit, approve and send manually."],
};

export default function Automation() {
  const [s, setS] = useState<any>(DEFAULTS);

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) return;
      apiFetch(`/settings/${uid}`).then((r) => (r.ok ? r.json() : null)).then((d) => {
        if (d) setS({ ...DEFAULTS, ...d });
      }).catch(() => {});
    });
  }, []);

  const flip = async (key: string) => {
    const uid = await currentUserId();
    if (!uid) return;
    const next = { ...s, [key]: !s[key] };
    setS(next);
    await apiFetch(`/settings/${uid}`, { method: "PUT", body: JSON.stringify({ [key]: next[key] }) }).catch(() => {});
  };

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Automation</h1>
      {(Object.keys(LABELS) as string[]).map((k) => (
        <div key={k} className="toggle-row">
          <div><strong>{LABELS[k][0]}</strong><small>{LABELS[k][1]}</small></div>
          <label className="switch"><input type="checkbox" checked={!!s[k]} onChange={() => flip(k)} /><i /></label>
        </div>
      ))}
      <div className="toggle-row locked">
        <div><strong>Approval required — ALWAYS ON</strong><small>Every submission needs your explicit approval. This switch does not exist by design and cannot be disabled.</small></div>
        <label className="switch"><input type="checkbox" checked readOnly disabled /><i /></label>
      </div>
    </div>
  );
}
