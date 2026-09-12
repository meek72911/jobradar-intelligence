"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

const ANSWER_KEYS = ["work_auth", "sponsorship", "relocation", "salary", "availability", "why_company", "why_role", "goals"];

export default function Settings() {
  const [answers, setAnswers] = useState<any>({});
  const [drafts, setDrafts] = useState<any>({});
  const [msg, setMsg] = useState("");

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) return;
      apiFetch(`/answers/${uid}`).then((r) => (r.ok ? r.json() : [])).then((rows: any[]) => {
        const m: any = {};
        rows.forEach((r) => { m[r.question_key] = r.answer; });
        setAnswers(m);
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
