"use client";

import { useState, type FormEvent } from "react";
import { supabase } from "../../lib/supabaseClient";

export default function SetupLogin() {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [verified, setVerified] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function setup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setMessage("");
    try {
      const client = supabase();
      if (!verified) {
        const { data, error } = await client.auth.verifyOtp({
          email: email.trim(),
          token: code.trim(),
          type: "invite",
        });
        if (error || !data.session) {
          setMessage("This invite code is invalid or expired. Check the email and code.");
          return;
        }
        setVerified(true);
        setCode("");
      }
      const { error } = await client.auth.updateUser({ password });
      if (error) {
        setMessage("Could not save this password. Try a different password.");
        return;
      }
      window.location.replace("/onboarding");
    } catch {
      setMessage("Could not reach JobRadar. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={{ maxWidth: 420, margin: "10vh auto", padding: 24 }}>
      <h1>Set up your JobRadar sign-in</h1>
      <p className="muted">Use your invitation code and choose a password.</p>
      <form className="card" onSubmit={setup}>
        <div className="field">
          <label htmlFor="invite-email">Email</label>
          <input id="invite-email" type="email" autoComplete="email" required disabled={verified || busy} value={email} onChange={(event) => setEmail(event.target.value)} />
        </div>
        {!verified && <div className="field">
          <label htmlFor="invite-code">Invitation code</label>
          <input id="invite-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6,10}" required disabled={busy} value={code} onChange={(event) => setCode(event.target.value)} />
        </div>}
        <div className="field">
          <label htmlFor="invite-password">New password</label>
          <input id="invite-password" type="password" autoComplete="new-password" minLength={12} required disabled={busy} value={password} onChange={(event) => setPassword(event.target.value)} />
        </div>
        <button type="submit" className="btn primary" disabled={busy}>{busy ? "Setting up…" : "Set password and continue"}</button>
        {message && <p role="alert" className="error">{message}</p>}
      </form>
    </main>
  );
}
