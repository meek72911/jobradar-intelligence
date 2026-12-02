"use client";
import { useEffect, useMemo, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

type Startup = {
  name: string;
  tier: string;
  careers_url: string;
  location_source: string;
  signal: { type: "funding_announcement" | "founded"; value: string; source: string; checked_on: string };
  recent_signal: boolean;
  register: boolean;
};

const locations: Record<string, [number, string]> = {
  pune: [0, "Pune"],
  india: [1, "Rest of India"],
  global: [2, "Global"],
};

function isStartup(value: unknown): value is Startup {
  if (typeof value !== "object" || value === null) return false;
  const row = value as Partial<Startup>;
  const signal = row.signal;
  return typeof row.name === "string" && typeof row.tier === "string" &&
    typeof row.careers_url === "string" && typeof row.location_source === "string" &&
    typeof row.recent_signal === "boolean" && typeof row.register === "boolean" &&
    !!signal && (signal.type === "funding_announcement" || signal.type === "founded") &&
    typeof signal.value === "string" && typeof signal.source === "string" &&
    typeof signal.checked_on === "string";
}

function publicLink(value: string) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

function EvidenceLink({ href, text }: { href: string; text: string }) {
  const url = publicLink(href);
  return url ? <a href={url} target="_blank" rel="noopener noreferrer">{text} ↗</a> : null;
}

export default function Companies() {
  const [rows, setRows] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const [startups, setStartups] = useState<Startup[] | null>(null);
  const [signalsLoading, setSignalsLoading] = useState(false);

  const loadSignals = async () => {
    setSignalsLoading(true);
    try {
      const r = await apiFetch("/startups");
      if (!r.ok) throw new Error("Startup evidence unavailable");
      const data = await r.json();
      if (!Array.isArray(data.candidates)) throw new Error("Invalid startup catalog");
      setStartups(data.candidates.filter(isStartup));
    } catch {
      setStartups(null);
    } finally {
      setSignalsLoading(false);
    }
  };
  useEffect(() => { void loadSignals(); }, []);

  const load = () => {
    apiFetch(`/companies`).then((r) => (r.ok ? r.json() : [])).then(setRows).catch(() => {});
  };
  useEffect(load, []);

  const toggle = async (c: any) => {
    const uid = await currentUserId();
    if (!uid) return;
    if (c.watched) {
      await apiFetch(`/watchlist/${uid}/${c.id}`, { method: "DELETE" }).catch(() => null);
    } else {
      await apiFetch(`/watchlist/${uid}`, { method: "POST", body: JSON.stringify({ company_id: c.id }) }).catch(() => null);
    }
    load();
  };

  const shown = useMemo(() => {
    const s = q.toLowerCase();
    return s ? rows.filter((c) => (c.name ?? "").toLowerCase().includes(s)) : rows;
  }, [rows, q]);

  const recent = (startups ?? [])
    .filter((company) => company.recent_signal && company.name.toLowerCase().includes(q.trim().toLowerCase()))
    .sort((a, b) => (locations[a.tier]?.[0] ?? 3) - (locations[b.tier]?.[0] ?? 3) || a.name.localeCompare(b.name));

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Companies <span className="muted small">follow for new-role alerts</span></h1>
      <div className="row" style={{ marginBottom: 12 }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search companies…" aria-label="Search companies" style={{ flex: 1, maxWidth: 320 }} />
      </div>
      <section aria-labelledby="startup-signals">
        <h2 id="startup-signals" style={{ fontSize: 18 }}>Recent startup signals</h2>
        <p className="small muted">Funding and founding evidence is separate from job verification. Watch-only companies aren’t imported into the feed.</p>
        {signalsLoading ? <div role="status" className="skel" style={{ height: 52, marginBottom: 12 }} aria-label="Loading startup signals" />
          : startups === null ? <p className="small muted">Startup signals are unavailable. <button className="btn" onClick={() => void loadSignals()}>Retry</button></p>
          : recent.length === 0 ? <p className="small muted">No recent startup signals match this view.</p>
          : recent.map((company) => (
            <article className="card" key={company.name}>
              <div className="spread">
                <strong>{company.name}</strong>
                <span className="badge">{company.register ? "Approved board" : "Watch-only"}</span>
              </div>
              <p className="small muted">
                {locations[company.tier]?.[1] || "Location not confirmed"} · {company.signal.type === "funding_announcement" ? "Funding announced" : "Founded"}{" "}
                <time dateTime={company.signal.value}>{company.signal.value}</time>
                {" · Checked "}<time dateTime={company.signal.checked_on}>{company.signal.checked_on}</time>
              </p>
              <div className="row small">
                <EvidenceLink href={company.signal.source} text="Evidence" />
                <EvidenceLink href={company.location_source} text="Location source" />
                <EvidenceLink href={company.careers_url} text="Official careers" />
              </div>
            </article>
          ))}
      </section>
      {shown.map((c) => (
        <div key={c.id} className="card">
          <div className="spread">
            <strong>{c.name}</strong>
            <button className="btn" onClick={() => toggle(c)}>{c.watched ? "Following ✓" : "Follow"}</button>
          </div>
          <p className="small muted">
            {c.open_roles ?? 0} active roles · team {c.team_size ?? "?"} · {c.ats_type}
          </p>
        </div>
      ))}
      {shown.length === 0 && <div className="empty"><strong>No companies yet.</strong><p className="small">Sourcing populates this list.</p></div>}
    </div>
  );
}
