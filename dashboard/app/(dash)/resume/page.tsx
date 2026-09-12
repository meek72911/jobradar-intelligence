"use client";
import { useEffect, useState } from "react";
import { apiFetch, authToken, currentUserId, API } from "../../../lib/supabaseClient";

export default function Resume() {
  const [versions, setVersions] = useState<any[]>([]);
  const [text, setText] = useState("");
  const [variant, setVariant] = useState("base");
  const [health, setHealth] = useState<any>(null);
  const [msg, setMsg] = useState("");

  const load = (uid: string) => {
    apiFetch(`/resumes/${uid}`).then((r) => (r.ok ? r.json() : [])).then(setVersions).catch(() => {});
  };

  useEffect(() => {
    currentUserId().then((uid) => { if (uid) load(uid); });
  }, []);

  const upload = async () => {
    const uid = await currentUserId();
    if (!uid) return;
    setMsg("Analyzing…");
    const r = await apiFetch(`/resumes/${uid}/upload`, {
      method: "POST", body: JSON.stringify({ source_text: text, variant_key: variant }),
    }).catch(() => null);
    if (!r || !r.ok) { setMsg("Upload failed."); return; }
    const j = await r.json();
    setHealth(j.health);
    setMsg(`Saved ${variant} as v${j.version}.`);
    setText("");
    load(uid);
  };

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Resume</h1>
      <div className="cols">
        <div className="card">
          <strong>Versions</strong>
          {versions.length === 0 && <p className="muted small">No resume yet — paste yours to begin.</p>}
          {versions.map((v: any) => (
            <div key={v.id ?? `${v.variant_key}-${v.version}`} className="small" style={{ padding: "6px 0", borderTop: "1px solid var(--border)" }}>
              {v.variant_key} · v{v.version}
            </div>
          ))}
        </div>
        <div className="card">
          <strong>Resume health</strong>
          <p className="muted small">How usable your resume is for matching/tailoring — not how good you are.</p>
          {!health && <p className="muted small">Upload to compute health.</p>}
          {health && (
            <>
              <div className="spread"><span>Overall</span><strong>{health.score} / 100</strong></div>
              {Object.entries(health.parts ?? {}).map(([k, v]) => (
                <div key={k} className="fitbar" style={{ gridTemplateColumns: "140px 1fr 44px" }}>
                  <span>{k}</span>
                  <div className="fittrack"><div className="fitfill" style={{ width: `${v}%` }} /></div>
                  <em>{v as number}%</em>
                </div>
              ))}
              {(health.missing_sections ?? []).length > 0 && (
                <p className="small muted">Missing: {(health.missing_sections as string[]).join(", ")}</p>
              )}
            </>
          )}
        </div>
      </div>
      <div className="card">
        <strong>Upload resume file</strong>
        <p className="muted small">PDF, DOCX or TXT up to 5MB. Text is extracted server-side, then the standard pipeline.</p>
        <div className="field"><label>Variant</label>
          <select value={variant} onChange={(e) => setVariant(e.target.value)}>
            <option value="base">Base</option>
            <option value="ai_automation">AI / automation</option>
            <option value="finance_adjacent">Finance-adjacent</option>
          </select>
        </div>
        <div className="field"><label>File</label>
          <input type="file" accept=".pdf,.docx,.txt,.md" onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            const uid = await currentUserId();
            if (!uid) return;
            setMsg("Parsing file…");
            const fd = new FormData();
            fd.append("file", f);
            fd.append("variant_key", variant);
            const token = await authToken();
            try {
              const r = await fetch(`${API}/resumes/${uid}/upload-file`, { method: "POST", headers: token ? { Authorization: `Bearer ${token}` } : {}, body: fd });
              const j = await r.json();
              if (!r.ok) throw new Error(j.detail ?? "parse failed");
              setHealth(j.health);
              setMsg(`Saved ${j.variant_key} as v${j.version}.`);
              load(uid);
            } catch (err: any) { setMsg(err.message ?? "Upload failed."); }
          }} />
        </div>
        <strong>Paste resume text</strong>
        <div className="field"><label>Variant</label>
          <select value={variant} onChange={(e) => setVariant(e.target.value)}>
            <option value="base">Base</option>
            <option value="ai_automation">AI / automation</option>
            <option value="finance_adjacent">Finance-adjacent</option>
          </select>
        </div>
        <div className="field"><textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste base resume…" /></div>
        <button className="btn primary" onClick={upload}>Analyze & save version</button>
        {msg && <p className="small muted">{msg}</p>}
      </div>
    </div>
  );
}
