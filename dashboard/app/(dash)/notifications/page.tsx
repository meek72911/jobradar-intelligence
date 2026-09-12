"use client";
import { useEffect, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";

export default function Notifications() {
  const [items, setItems] = useState<any[]>([]);

  useEffect(() => {
    currentUserId().then(async (uid) => {
      if (!uid) return;
      const [feed, inbox, funnel] = await Promise.all([
        apiFetch(`/feed/${uid}`).then((r) => (r.ok ? r.json() : [])).catch(() => []),
        apiFetch(`/inbox/${uid}`).then((r) => (r.ok ? r.json() : [])).catch(() => []),
        apiFetch(`/metrics/funnel/${uid}`).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      ]);
      const list: any[] = [];
      const pending = (feed as any[]).filter((m) => m.status === "pending" || m.status === "saved").length;
      if (pending > 0) list.push({ icon: "✓", text: `${pending} applications ready for review`, href: "/approvals" });
      (inbox as any[]).filter((m) => (m.parsed_status ?? "").startsWith("Interview")).slice(0, 5).forEach((m) =>
        list.push({ icon: "📅", text: `Interview update: ${(m.raw_snippet ?? "").slice(0, 80)}`, href: "/inbox" }));
      (inbox as any[]).filter((m) => (m.parsed_status ?? "").startsWith("Verification")).slice(0, 3).forEach((m) =>
        list.push({ icon: "⚠", text: `Verification needed: ${(m.raw_snippet ?? "").slice(0, 80)}`, href: "/inbox" }));
      if ((funnel?.submitted ?? 0) > 0 && (funnel?.interviews ?? 0) === 0)
        list.push({ icon: "📈", text: `${funnel.submitted} submitted, no interviews yet — review targeting`, href: "/insights" });
      setItems(list);
    });
  }, []);

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Notifications</h1>
      {items.length === 0 && <div className="empty"><strong>All quiet.</strong><p className="small">High-value matches, submissions, replies and verification needs appear here.</p></div>}
      {items.map((n, i) => (
        <a key={i} href={n.href} className="card" style={{ display: "block", textDecoration: "none", color: "inherit" }}>
          <strong>{n.icon} {n.text}</strong>
        </a>
      ))}
    </div>
  );
}
