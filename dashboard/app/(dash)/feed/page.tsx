"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";
import { JobCard } from "../../../components/JobCard";
import { EmptyState } from "../../../components/ui";

type Scan = {
  status: "idle" | "running" | "complete" | "partial" | "failed" | "stopped";
  started_at?: string;
  finished_at?: string;
  events?: { message: string; url?: string; source_url?: string }[];
  new_matches?: number;
  new_employer_leads?: number;
  leads_checked?: number;
  careers_found?: number;
  sources_checked?: number;
  sources_total?: number;
  jobs_verified?: number;
  matches?: number;
  auto_scan?: boolean;
  next_scan_at?: string;
};

type Match = {
  id: string;
  status: string;
  postings?: { title?: string; location?: string; companies?: { name?: string } };
};

function scanMessage(scan: Scan) {
  switch (scan.status) {
    case "running": return "Checking employer careers pages…";
    case "complete":
    case "partial":
      return [
        ...(typeof scan.new_matches === "number" ? [`${scan.new_matches} new this scan`] : []),
        `${scan.jobs_verified ?? 0} open roles verified`,
        `${scan.matches ?? 0} shortlist matches`,
        ...(scan.leads_checked ? [`${scan.leads_checked} employer leads checked`] : []),
      ].join(" · ") + (scan.status === "partial" ? ". See scan log for skipped sources." : "");
    case "failed": return "Last scan failed. Your earlier matches are still available.";
    case "stopped": return "Automatic scanning is off.";
    default: return "Scan employer careers pages and add matches to your shortlist.";
  }
}

function ScanEvents({ scan }: { scan: Scan }) {
  if (!scan.events?.length) return null;
  return (
    <ul className="scan-events">
      {scan.events.map(({ message, url, source_url }, index) => (
        <li key={index}>
          {message}
          {url?.startsWith("https://") && <a href={url} target="_blank" rel="noreferrer" aria-label={`Source for ${message}`}>{source_url ? "Employer page ↗" : "Source ↗"}</a>}
          {source_url?.startsWith("https://") && <a href={source_url} target="_blank" rel="noreferrer">Discovery source ↗</a>}
        </li>
      ))}
    </ul>
  );
}

export default function Feed() {
  const [items, setItems] = useState<Match[]>([]);
  const [query, setQuery] = useState("");
  const [savedOnly, setSavedOnly] = useState(false);
  const [visible, setVisible] = useState(30);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [scan, setScan] = useState<Scan>({ status: "idle" });
  const [logOpen, setLogOpen] = useState(false);
  const [history, setHistory] = useState<Scan[]>([]);
  const [logState, setLogState] = useState<"loading" | "ready" | "error">("loading");
  const [logAttempt, setLogAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadFeed = useCallback(async () => {
    try {
      const uid = await currentUserId();
      if (!uid) throw new Error("Sign in first");
      const response = await apiFetch(`/feed/${uid}?limit=300&compact=true`);
      if (!response.ok) throw new Error("Feed failed");
      setItems(await response.json());
      setState("ready");
    } catch {
      setState("error");
    }
  }, []);

  useEffect(() => {
    setQuery(new URLSearchParams(window.location.search).get("q") ?? "");
    void loadFeed();
    apiFetch("/job-scan").then(async (response) => {
      if (response.ok) setScan(await response.json());
    }).catch(() => {});
  }, [loadFeed]);

  useEffect(() => {
    if (scan.status !== "running" && !scan.auto_scan) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const response = await apiFetch("/job-scan");
        if (!response.ok) throw new Error("Scan status unavailable");
        const next: Scan = await response.json();
        if (disposed) return;
        setError("");
        setScan(next);
        if (next.finished_at !== scan.finished_at && (next.status === "complete" || next.status === "partial")) void loadFeed();
        if (next.status === "running" || next.auto_scan) timer = setTimeout(poll, next.status === "running" ? 2000 : 60000);
      } catch {
        if (disposed) return;
        setError("Can’t check scan status. Retrying…");
        timer = setTimeout(poll, 5000);
      }
    }
    timer = setTimeout(poll, scan.status === "running" ? 1500 : 60000);
    return () => { disposed = true; clearTimeout(timer); };
  }, [scan.status, scan.auto_scan, scan.finished_at, loadFeed]);

  useEffect(() => {
    if (!logOpen) return;
    let disposed = false;
    setLogState("loading");
    apiFetch("/job-scan/logs").then(async (response) => {
      if (!response.ok) throw new Error("Scan log unavailable");
      const reports: Scan[] = await response.json();
      if (!disposed) {
        setHistory(reports);
        setLogState("ready");
      }
    }).catch(() => {
      if (!disposed) setLogState("error");
    });
    return () => { disposed = true; };
  }, [logOpen, logAttempt, scan.finished_at]);

  const lastScan = scan.events?.length ? scan : history[0];
  const previousScans = history.filter((report) => report.started_at !== lastScan?.started_at);

  const scanning = scan.auto_scan || scan.status === "running";

  const controlScan = async () => {
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch("/job-scan", { method: scanning ? "DELETE" : "POST" });
      const next = await response.json();
      if (!response.ok) throw new Error(typeof next.detail === "string" ? next.detail : "Could not change the scan. Try again.");
      setScan(next);
      if (next.status === "complete" || next.status === "partial") void loadFeed();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not change the scan. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const filtered = items.filter((match) => {
    if (match.status === "skipped" || (savedOnly && match.status !== "saved")) return false;
    const posting = match.postings;
    return [posting?.title, posting?.companies?.name, posting?.location]
      .join(" ").toLowerCase().includes(query.trim().toLowerCase());
  });

  return (
    <section className="shortlist">
      <div className="spread shortlist-heading">
        <h1>Your jobs</h1>
        <button className={`btn ${scanning ? "danger" : "primary"}`} disabled={busy} onClick={controlScan}>
          {busy ? "Please wait…" : scanning ? "Stop scanning" : "Start scanning"}
        </button>
      </div>
      <p className="small muted" role="status">
        {scanMessage(scan)}
        {scan.auto_scan && scan.next_scan_at && <><br />Automatic scanning is on · next check after <time dateTime={scan.next_scan_at}>{new Date(scan.next_scan_at).toLocaleString()}</time></>}
      </p>
      {error && <p className="small error" role="alert">{error}</p>}
      <details className="scan-log" onToggle={(event) => setLogOpen(event.currentTarget.open)}>
        <summary>Scan log</summary>
        {lastScan && (
          <>
            {lastScan.started_at && <time className="small muted" dateTime={lastScan.started_at}>{new Date(lastScan.started_at).toLocaleString()}</time>}
            <ScanEvents scan={lastScan} />
          </>
        )}
        {logState === "loading" && <div className="skel" aria-label="Loading scan log" style={{ height: 24 }} />}
        {logState === "error" && <p className="small">Couldn’t load scan history. <button className="btn" onClick={() => setLogAttempt((value) => value + 1)}>Retry</button></p>}
        {logState === "ready" && !lastScan && <p className="small muted">Run a scan to see which employers were checked.</p>}
        {previousScans.map((report) => (
          <details className="scan-log-past" key={report.started_at}>
            <summary>{report.started_at && new Date(report.started_at).toLocaleString()} · {report.status} · {report.matches ?? 0} matches</summary>
            <ScanEvents scan={report} />
          </details>
        ))}
      </details>
      <div className="row shortlist-filters">
        <input value={query} onChange={(event) => { setQuery(event.target.value); setVisible(30); }} placeholder="Filter shortlist" aria-label="Filter shortlist" />
        <button className={`chipbtn${savedOnly ? " on" : ""}`} aria-pressed={savedOnly} onClick={() => { setSavedOnly(!savedOnly); setVisible(30); }}>Saved</button>
      </div>
      {state === "loading" && <div className="skel" aria-label="Loading jobs" style={{ height: 100 }} />}
      {state === "error" && <div className="error">Couldn’t load your jobs. <button className="btn" onClick={loadFeed}>Retry</button></div>}
      {state === "ready" && filtered.length === 0 && (
        <>
          <EmptyState title={savedOnly || query.trim() ? "No jobs match these filters" : "No shortlist matches"} hint="Start scan checks employer pages using your profile preferences." />
          {(savedOnly || query.trim()) && (
            <div className="shortlist-reset">
              <button className="btn" onClick={() => { setQuery(""); setSavedOnly(false); setVisible(30); }}>
                {items.some((match) => match.status !== "skipped") ? "Show all matches" : "Clear filters"}
              </button>
            </div>
          )}
        </>
      )}
      {state === "ready" && filtered.slice(0, visible).map((match) => (
        <JobCard key={match.id} match={match} onStatusChange={(status) => setItems((rows) => rows.map((row) => row.id === match.id ? { ...row, status } : row))} />
      ))}
      {state === "ready" && filtered.length > visible && <button className="btn" onClick={() => setVisible(visible + 30)}>Show more jobs</button>}
    </section>
  );
}
