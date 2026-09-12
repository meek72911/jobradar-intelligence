"use client";
import { useState } from "react";
import { supabase, hasSupabaseEnv } from "../../lib/supabaseClient";

export default function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const signIn = async () => {
    setBusy(true); setMsg("");
    try {
      const { error } = await supabase().auth.signInWithPassword({ email, password });
      if (error) throw error;
      window.location.href = "/feed";
    } catch (e: any) {
      setMsg(e.message ?? "Sign in failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ maxWidth: 380, margin: "12vh auto", padding: 24 }}>
      <h1 style={{ marginTop: 0 }}>Job Agent</h1>
      <p className="muted small">Sign in with your Supabase account. API calls carry your session token.</p>
      {!hasSupabaseEnv() && (
        <div className="card" style={{ marginTop: 12 }}>
          <strong>Local tour mode</strong>
          <p className="muted small">No login needed. Continue with the demo identity — the API runs in dev-bypass.</p>
          <button className="btn primary" onClick={() => {
            window.localStorage.setItem("user_id", "85cec785-c9e0-4b22-83cf-e6e27356e3b7");
            window.location.href = "/home";
          }}>
            Enter without login →
          </button>
        </div>
      )}
      <div style={{ display: "flex", flexDirection: "column", gap: 10, marginTop: 12 }}>
        <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" type="email" aria-label="Email" />
        <input value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password" type="password" aria-label="Password"
          onKeyDown={(e) => { if (e.key === "Enter") signIn(); }} />
        <button className="btn primary" onClick={signIn} disabled={busy || !hasSupabaseEnv()}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </div>
      {msg && <div className="error" style={{ marginTop: 12 }}>{msg}</div>}
    </div>
  );
}
