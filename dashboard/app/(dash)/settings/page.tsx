"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

const ANSWER_KEYS = ["work_auth", "sponsorship", "relocation", "salary", "availability", "why_company", "why_role", "goals"];
const PREFS: [string, string][] = [
  ["remote_mode", "Remote / Hybrid / Onsite"],
  ["salary_min", "Salary min"],
  ["salary_max", "Salary max"],
  ["employment_type", "Employment type"],
  ["industries", "Industries (comma separated)"],
  ["company_size", "Company size"],
];

export default function Settings() {
  const [answers, setAnswers] = useState<any>({});
  const [drafts, setDrafts] = useState<any>({});
  const [prefs, setPrefs] = useState<any>({});
  const [msg, setMsg] = useState("");

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) return;
      apiFetch(`/answers/${uid}`).then((r) => (r.ok ? r.json() : [])).then((rows: any[]) => {
        const m: any = {};
        rows.forEach((r) => { m[r.question_key] = r.answer; });
        setAnswers(m);
      }).catch(() => {});
      apiFetch(`/profile/${uid}`).then((r) => (r.ok ? r.json() : null)).then((p) => {
        if (p) setPrefs(p);
      }).catch(() => {});
    });
  }, []);

  const save = async (key: string) => {
    const uid = await currentUserId();
    if (!uid) return;
    await apiFetch(`/answers/${uid}/${key}`, {
      method: "PUT", body: JSON.stringify({ answer: drafts[key] ?? answers[key] ?? "", approved: true }),
    }).catch(() => null);
    setMsg(`Saved: ${key}`);
  };

  const clearMail = async () => {
    const uid = await currentUserId();
    if (!uid || !window.confirm("Delete all imported job-mail history?")) return;
    await apiFetch(`/inbox/${uid}/messages`, { method: "DELETE" }).catch(() => null);
    setMsg("Imported mail history cleared.");
  };

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Settings</h1>
      <div className="card">
        <strong>Answer library</strong>
        <p className="muted small">Your approved answers — reused as context instead of reinvented. You own every word.</p>
        {ANSWER_KEYS.map((k) => (
          <div key={k} className="field">
            <label>{k.replace(/_/g, " ")}</label>
            <div className="row">
              <input
                style={{ flex: 1 }}
                value={drafts[k] ?? answers[k] ?? ""}
                onChange={(e) => setDrafts({ ...drafts, [k]: e.target.value })}
                placeholder="Not set"
              />
              <button className="btn" onClick={() => save(k)}>Save</button>
            </div>
          </div>
        ))}
      </div>
      <div className="card">
        <strong>Application preferences</strong>
        <p className="muted small">Used by matching and pre-filled into applications.</p>
        {PREFS.map(([k, label]) => (
          <div key={k} className="field">
            <label>{label}</label>
            <div className="row">
              <input
                style={{ flex: 1 }}
                value={prefs[k] ?? ""}
                onChange={(e) => setPrefs({ ...prefs, [k]: e.target.value })}
              />
              <button className="btn" onClick={async () => {
                const uid = await currentUserId();
                if (uid) apiFetch(`/profile/${uid}`, { method: "POST", body: JSON.stringify({ [k]: prefs[k] ?? "" }) });
                setMsg(`Saved: ${label}`);
              }}>Save</button>
            </div>
          </div>
        ))}
      </div>
      <div className="card">
        <strong>Application preferences</strong>
        <p className="muted small">Used by matching and pre-filled into applications.</p>
        {PREFS.map(([k, label]) => (
          <div key={k} className="field">
            <label>{label}</label>
            <div className="row">
              <input
                style={{ flex: 1 }}
                value={prefs[k] ?? ""}
                onChange={(e) => setPrefs({ ...prefs, [k]: e.target.value })}
              />
              <button className="btn" onClick={async () => {
                const uid = await currentUserId();
                if (uid) apiFetch(`/profile/${uid}`, { method: "POST", body: JSON.stringify({ [k]: prefs[k] ?? "" }) });
                setMsg(`Saved: ${label}`);
              }}>Save</button>
            </div>
          </div>
        ))}
      </div>
      <div className="card">
        <strong>Privacy</strong>
        <p className="muted small">What we read (job mail you connect), why (status + verification), what we store (parsed outcomes), what we don&apos;t (personal mail, attachments, model training on your mailbox).</p>
        <div className="row">
          <button className="btn danger" onClick={clearMail}>Delete imported mail history</button>
        </div>
      </div>
      {msg && <p className="small muted">{msg}</p>}
    </div>
  );
}
