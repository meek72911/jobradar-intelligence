"use client";
import { useState } from "react";
import { apiFetch } from "../../../lib/supabaseClient";

type Evidence = { id: number; url: string; collected_at: string; snippet: string; kind: string };
type BizEmail = { email: string; label: string; evidence_url: string; collected_at: string; evidence_snippet: string };
type Person = {
  id: string; name: string; title: string; company: string; company_domain: string; status: string;
  role_category: string; profile_url: string | null; business_emails: BizEmail[]; email_status: string;
  evidence: Evidence; confidence: number; confidence_label: string; verification_status: string;
  explanation: string; possible_duplicates: string[];
};
type Job = { title: string; location: string; url: string; collected_at: string };
type Company = { id: string; name: string; domain: string; job_count?: number; jobs?: Job[]; jobs_collected_at?: string; crawled_at?: string | null; recruiting_contacts?: Person[] };
type CompanyContact = { email: string; scope: string; evidence_url: string; collected_at: string };
type Result = { query: string; interpreted: Record<string, unknown>; companies: Company[]; people: Person[]; company_contacts: CompanyContact[]; notes: string[]; empty_reason: string };

const EXAMPLES = [
  "Find startups in Pune hiring AI engineers",
  "Find recruiting contacts at Druva",
  "Find software engineers working at Mindtickle",
];

function Source({ e }: { e: Evidence }) {
  return (
    <div className="card" style={{ background: "var(--surface2, #1a1f2b)", marginTop: 8 }}>
      <div className="small muted">Source ({e.kind}) · collected {e.collected_at.slice(0, 10)}</div>
      <a className="small" href={e.url} target="_blank" rel="noreferrer noopener" style={{ wordBreak: "break-all" }}>{e.url}</a>
      <p className="small mono" style={{ margin: "6px 0 0", overflowWrap: "anywhere" }}>“{e.snippet}”</p>
    </div>
  );
}

function PersonCard({ p }: { p: Person }) {
  const [open, setOpen] = useState(false);
  const none = p.business_emails.length === 0;
  return (
    <div className="card" data-testid="person-card">
      <div className="spread" style={{ gap: 8, alignItems: "flex-start" }}>
        <div style={{ minWidth: 0 }}>
          <strong>{p.name}</strong>
          <div className="small">{p.title}</div>
          <div className="small muted">{p.company} · {p.company_domain}</div>
        </div>
        <span className="badge" title={p.verification_status}>{p.confidence_label} · {p.confidence.toFixed(2)}</span>
      </div>
      <div className="small" style={{ marginTop: 8 }}>
        {none ? <span className="muted"><strong>NO PUBLIC BUSINESS EMAIL FOUND</strong></span> : p.business_emails.map((e) => (
          <div key={e.email}><span className="mono">{e.email}</span> <span className="pill">publicly observed</span></div>
        ))}
      </div>
      {p.status !== "current" && <div className="small" style={{ color: "#f59e0b" }}>Status: {p.status.replace("_", " ")}</div>}
      {p.possible_duplicates.length > 0 && <div className="small" style={{ color: "#f59e0b" }}>Similar name at same company; not merged.</div>}
      <div className="row" style={{ marginTop: 8, gap: 8, flexWrap: "wrap" }}>
        {p.profile_url && <a className="btn" href={p.profile_url} target="_blank" rel="noreferrer noopener">Profile link</a>}
        <button className="btn" onClick={() => setOpen(!open)} aria-expanded={open} style={{ minHeight: 44 }}>{open ? "Hide evidence" : "Show evidence"}</button>
      </div>
      {open && (
        <div>
          <p className="small">{p.explanation}</p>
          <Source e={p.evidence} />
          {p.business_emails.map((e) => (
            <Source key={e.email} e={{ id: 0, url: e.evidence_url, collected_at: e.collected_at, snippet: e.evidence_snippet, kind: "email" }} />
          ))}
        </div>
      )}
    </div>
  );
}

export default function People() {
  const [q, setQ] = useState("");
  const [state, setState] = useState<"idle" | "loading" | "error" | "done">("idle");
  const [res, setRes] = useState<Result | null>(null);
  const [err, setErr] = useState("");

  const run = async (text: string) => {
    const query = text.trim();
    if (query.length < 2) return;
    setQ(query); setState("loading"); setErr("");
    try {
      const r = await apiFetch(`/people/search?q=${encodeURIComponent(query)}`);
      if (!r.ok) throw new Error(r.status === 401 ? "Sign in first" : `Search failed (${r.status})`);
      setRes(await r.json()); setState("done");
    } catch (e: any) {
      setErr(e?.message ?? "Network error"); setState("error");
    }
  };

  const peopleShown = res ? res.people : [];
  return (
    <div style={{ maxWidth: 720 }}>
      <h1 style={{ marginTop: 0 }}>People &amp; Companies <span className="muted small">public sources only</span></h1>
      <form onSubmit={(e) => { e.preventDefault(); run(q); }} className="row" style={{ gap: 8 }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask: startups in Pune hiring AI engineers" aria-label="Search" style={{ flex: 1, minHeight: 44 }} />
        <button className="btn" type="submit" style={{ minHeight: 44 }} disabled={state === "loading"}>Search</button>
      </form>
      <div className="chips" style={{ margin: "8px 0 14px", display: "flex", gap: 6, flexWrap: "wrap" }}>
        {EXAMPLES.map((x) => <button key={x} className="chip" onClick={() => run(x)}>{x}</button>)}
      </div>

      {state === "idle" && <div className="empty"><strong>Search jobs, companies and public professionals.</strong><p className="small">Every name, role and email shows the page it came from and when it was collected. No email is ever guessed.</p></div>}
      {state === "loading" && <div aria-busy="true"><div className="skel" style={{ height: 84, marginBottom: 10 }} /><div className="skel" style={{ height: 84 }} /></div>}
      {state === "error" && <div className="error">{err} <button className="btn" onClick={() => run(q)}>Retry</button></div>}
      {state === "done" && res && (
        <div>
          <p className="small muted">Understood as <strong>{String(res.interpreted.intent).replace(/_/g, " ")}</strong>
            {res.interpreted.city ? ` · ${res.interpreted.city}` : ""}{(res.interpreted.role_terms as string[])?.length ? ` · ${(res.interpreted.role_terms as string[]).join(", ")}` : ""}</p>
          {res.empty_reason && res.companies.length === 0 && peopleShown.length === 0 && (
            <div className="empty"><strong>Nothing found.</strong><p className="small">{res.empty_reason}</p></div>
          )}
          {res.companies.map((c) => (
            <div key={c.id} className="card" data-testid="company-card">
              <div className="spread"><strong>{c.name}</strong><span className="small muted">{c.domain}</span></div>
              {c.jobs?.map((j) => (
                <div key={j.url} className="small" style={{ marginTop: 6 }}>
                  <a href={j.url} target="_blank" rel="noreferrer noopener">{j.title}</a> <span className="muted">· {j.location}</span>
                </div>
              ))}
              {c.jobs_collected_at && <div className="small muted" style={{ marginTop: 6 }}>Jobs collected {c.jobs_collected_at.slice(0, 10)}</div>}
              {c.crawled_at === null && <div className="small muted">Team pages not crawled yet.</div>}
            </div>
          ))}
          {peopleShown.length > 0 && <h3 style={{ margin: "14px 0 6px" }}>Public professionals ({peopleShown.length})</h3>}
          {peopleShown.map((p) => <PersonCard key={p.id} p={p} />)}
          {res.company_contacts.length > 0 && (
            <div className="card"><strong>Company-level public addresses</strong>
              {res.company_contacts.map((c) => (
                <div key={c.email} className="small"><span className="mono">{c.email}</span> <span className="pill">{c.scope.replace("_", " ")}</span>
                  <div className="muted" style={{ overflowWrap: "anywhere" }}>{c.evidence_url} · {c.collected_at.slice(0, 10)}</div></div>
              ))}
            </div>
          )}
          {res.notes.map((n) => <p key={n} className="small muted">{n}</p>)}
        </div>
      )}
    </div>
  );
}
