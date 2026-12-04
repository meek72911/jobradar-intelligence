"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch, currentUserId } from "../../lib/supabaseClient";

const tailoringEnabled = process.env.NEXT_PUBLIC_ENABLE_TAILORING !== "false";
const initialPreferences = tailoringEnabled
  ? { target_roles: "AI Engineer", locations: "Remote", seniority: "mid" }
  : {
      target_roles: "AI Solutions Engineer, Forward Deployed Engineer, GenAI Engineer, AI Automation Engineer, AI Business Analyst, AI Product Associate, Founder's Office — AI",
      locations: "Pune, India",
      seniority: "entry",
    };

const STEPS = ["Profile", "Resume", "Job preferences", "Automation", "Email (optional)", "Done"];

export default function Onboarding() {
  const [step, setStep] = useState(0);
  const [form, setForm] = useState<any>(initialPreferences);
  const [resume, setResume] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();

  const set = (k: string, v: any) => setForm((f: any) => ({ ...f, [k]: v }));

  const saveProfilePrefs = async () => {
    const uid = await currentUserId();
    if (!uid) { setMsg("Sign in first."); return null; }
    const roles = String(form.target_roles ?? "").split(",").map((s: string) => s.trim()).filter(Boolean);
    const locs = String(form.locations ?? "").split(",").map((s: string) => s.trim()).filter(Boolean);
    try {
      const response = await apiFetch(`/profile/${uid}`, {
        method: "POST",
        body: JSON.stringify({ target_roles: roles, locations: locs, seniority: form.seniority ?? "mid",
          name: form.name ?? "", headline: form.headline ?? "", location: form.location ?? "",
          years_experience: form.years ?? "", education: form.education ?? "",
          work_authorization: form.work_auth ?? "", sponsorship_required: !!form.sponsorship,
          selectivity: form.selectivity ?? "balanced" }),
      });
      if (!response.ok) throw new Error("Profile save failed");
    } catch {
      setMsg("Could not save your profile. Try again.");
      return null;
    }
    return uid;
  };

  const next = async () => {
    setMsg("");
    if (!tailoringEnabled) {
      if (step === 0) { setStep(2); return; }
      setBusy(true);
      try {
        const uid = await saveProfilePrefs();
        if (!uid) return;
        const response = await apiFetch(`/matching/run/${uid}`, { method: "POST" });
        if (!response.ok) throw new Error("Matching failed");
        router.push("/feed");
      } catch {
        setMsg("Your preferences are saved. Try building your shortlist again.");
      } finally {
        setBusy(false);
      }
      return;
    }
    if (step === 0) {
      const uid = await saveProfilePrefs();
      if (!uid) return;
    }
    if (step === 2) {
      const uid = await saveProfilePrefs();
      if (!uid) return;
    }
    if (step === 1) {
      const uid = await currentUserId();
      if (uid && resume.trim().length >= 50) {
        await apiFetch(`/resumes/${uid}/upload`, {
          method: "POST", body: JSON.stringify({ source_text: resume, variant_key: "base" }),
        });
      }
    }
    if (step === 3) {
      const uid = await currentUserId();
      if (uid) {
        await apiFetch(`/settings/${uid}`, {
          method: "PUT", body: JSON.stringify({ discovery_on: true, auto_tailor_on: tailoringEnabled }),
        }).catch(() => null);
      }
    }
    if (step >= STEPS.length - 1) router.push("/home");
    else setStep(step + 1);
  };

  return (
    <div style={{ maxWidth: 560, margin: "6vh auto", padding: 24 }}>
      <h1 style={{ marginTop: 0 }}>Welcome to JobRadar</h1>
      {tailoringEnabled && <div className="onboard-steps">
        {STEPS.map((s, i) => <span key={s} className={i <= step ? "on" : ""} title={s} />)}
      </div>}
      <p className="muted">{tailoringEnabled ? `Step ${step + 1} of ${STEPS.length} — ${STEPS[step]}` : `Step ${step === 0 ? 1 : 2} of 2 — ${STEPS[step]}`}</p>

      {step === 0 && (
        <>
          <div className="field"><label>Name</label><input value={form.name ?? ""} onChange={(e) => set("name", e.target.value)} /></div>
          <div className="field"><label>Headline</label><input value={form.headline ?? ""} onChange={(e) => set("headline", e.target.value)} placeholder="Senior AI Engineer" /></div>
          <div className="field"><label>Home location</label><input value={form.location ?? ""} onChange={(e) => set("location", e.target.value)} placeholder="Pune, India" /></div>
          <div className="field"><label>Years of experience</label><input value={form.years ?? ""} onChange={(e) => set("years", e.target.value)} placeholder="4" /></div>
          <div className="field"><label>Education</label><input value={form.education ?? ""} onChange={(e) => set("education", e.target.value)} placeholder="BSc Computer Science" /></div>
          <div className="field"><label>Work authorization</label><input value={form.work_auth ?? ""} onChange={(e) => set("work_auth", e.target.value)} placeholder="Authorized, no sponsorship needed" /></div>
          <div className="row">
            <label className="small"><input type="checkbox" checked={!!form.sponsorship} onChange={(e) => set("sponsorship", e.target.checked)} /> Require sponsorship</label>
          </div>
        </>
      )}
      {step === 1 && (
        <div className="field"><label>Base resume (paste text — PDF/DOCX parsing arrives with the extension)</label>
          <textarea rows={10} value={resume} onChange={(e) => setResume(e.target.value)} placeholder="Paste resume…" /></div>
      )}
      {step === 2 && (
        <>
          <div className="field"><label>Target roles (comma separated)</label><input value={form.target_roles} onChange={(e) => set("target_roles", e.target.value)} /></div>
          <div className="field"><label>Locations (comma separated)</label><input value={form.locations} onChange={(e) => set("locations", e.target.value)} /></div>
          <div className="field"><label>Seniority</label>
            <select value={form.seniority} onChange={(e) => set("seniority", e.target.value)}>
              <option value="intern">Internship</option><option value="entry">Entry-level</option>
              <option value="mid">Experienced</option><option value="senior">Senior</option>
            </select>
          </div>
          <div className="field"><label>Discovery sensitivity</label>
            <select value={form.selectivity ?? "balanced"} onChange={(e) => set("selectivity", e.target.value)}>
              <option value="selective">Highly selective — strongest only</option>
              <option value="balanced">Balanced — strong + decent</option>
              <option value="broad">Broad — more jobs, lower threshold</option>
            </select>
          </div>
        </>
      )}
      {step === 3 && (
        <div className="card">
          <strong>Automation defaults</strong>
          <p className="small muted">Discovery on · {tailoringEnabled ? "Auto-tailoring on" : "AI tailoring off"} · Approval always required.</p>
          {!tailoringEnabled && <p className="small muted">You can review and approve roles, apply on the employer’s site with your own resume, and track your applications here.</p>}
        </div>
      )}
      {step === 4 && (
        <div className="card">
          <strong>Email connection (optional)</strong>
          <p className="small muted">Gmail/Outlook OAuth arrives with credentials. When connected: job-related mail only — confirmations, recruiter replies, interviews, verification codes. Never personal mail, never auto-send. You can skip this forever.</p>
        </div>
      )}
      {step === 5 && (
        <div className="card">
          <strong>Discovery starts now.</strong>
          <p className="small muted">Fresh roles flow into Discover; strong ones surface in your morning brief. Nothing submits without you.</p>
        </div>
      )}

      <div className="row" style={{ marginTop: 12 }}>
        {step > 0 && <button className="btn" disabled={busy} onClick={() => setStep(tailoringEnabled ? step - 1 : 0)}>Back</button>}
        <button className="btn primary" disabled={busy} onClick={next}>{busy ? "Building shortlist…" : !tailoringEnabled && step === 2 ? "Build my shortlist" : step >= STEPS.length - 1 ? "Open Home →" : step === 4 ? "Skip for now →" : "Continue →"}</button>
      </div>
      {msg && <p className="small muted" role="alert">{msg}</p>}
    </div>
  );
}
