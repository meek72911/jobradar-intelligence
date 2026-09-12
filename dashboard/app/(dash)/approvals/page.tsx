"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";
import { JobCard } from "../../../components/JobCard";
import { EmptyState } from "../../../components/ui";

export default function Approvals() {
  const [items, setItems] = useState<any[]>([]);
  const [state, setState] = useState<"loading" | "error" | "ready">("loading");

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) return;
      apiFetch(`/feed/${uid}`)
        .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then((d) => {
          setItems((d as any[]).filter((m) => m.status === "pending" || m.status === "saved"));
          setState("ready");
        })
        .catch(() => setState("error"));
    });
  }, []);

  if (state === "loading") return <div className="skel" style={{ height: 84 }} />;
  if (state === "error") return <div className="error">Approvals failed to load. <button className="btn" onClick={() => location.reload()}>Retry</button></div>;

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>
        Approvals <span className="muted small">{items.length} application{items.length === 1 ? "" : "s"} ready for review</span>
      </h1>
      <p className="muted small">Nothing submits until you approve it here. Review the diff, then approve or reject.</p>
      {items.length === 0 && <EmptyState title="Inbox zero" hint="No applications waiting. New matches land here after tailoring." />}
      {items.map((m) => <JobCard key={m.id} match={m} />)}
    </div>
  );
}
