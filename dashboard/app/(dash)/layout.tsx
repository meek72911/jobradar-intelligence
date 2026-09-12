"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase, currentUserId, hasSupabaseEnv, apiFetch } from "../../lib/supabaseClient";
const NAV = [
  { href: "/home", label: "Home" },
  { href: "/feed", label: "Discover" },
  { href: "/swipe", label: "Swipe" },
  { href: "/approvals", label: "Approvals", badge: true },
  { href: "/applications", label: "Applications" },
  { href: "/inbox", label: "Inbox" },
  { href: "/tracker", label: "Tracker" },
  { href: "/resume", label: "Resume" },
  { href: "/companies", label: "Companies" },
  { href: "/insights", label: "Insights" },
];
const NAV2 = [
  { href: "/automation", label: "Automation" },
  { href: "/research", label: "Research" },
  { href: "/notifications", label: "Notifications" },
  { href: "/settings", label: "Settings" },
];

export default function DashLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [uid, setUid] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  const [pending, setPending] = useState<number | null>(null);

  useEffect(() => {
    currentUserId().then((id) => {
      setUid(id);
      setChecked(true);
      if (!id) { router.replace("/login"); return; }
      apiFetch(`/profile/${id}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((p) => { if (!p) router.replace("/onboarding"); })
        .catch(() => {});
      apiFetch(`/feed/${id}`)
        .then((r) => (r.ok ? r.json() : []))
        .then((d) => setPending((d as any[]).filter((m) => m.status === "pending" || m.status === "saved").length))
        .catch(() => setPending(null));
    });
  }, [router]);

  const signOut = async () => {
    try { await supabase().auth.signOut(); } catch { /* dev mode */ }
    if (typeof window !== "undefined") window.localStorage.removeItem("user_id");
    router.replace("/login");
  };

  if (!checked) return <div className="content"><div className="skel" style={{ height: 84 }} /></div>;
  if (!uid) return null;

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand"><a href="/" style={{ color: "inherit", textDecoration: "none" }}>Job Agent</a><small>apply where competitive</small></div>
        {NAV.map((n) => (
          <a key={n.href} className="navlink" href={n.href}>
            {n.label}
            {"badge" in n && (n as any).badge && pending !== null && pending > 0 && (
              <span className="navbadge">{pending > 99 ? "99+" : pending}</span>
            )}
          </a>
        ))}
        <div className="navsep" />
        {NAV2.map((n) => (
          <a key={n.href} className="navlink small" href={n.href}>{n.label}</a>
        ))}
        <div className="health"><span className="dot" />adapters ok</div>
        <button className="btn small" onClick={signOut} style={{ margin: 10 }}>
          Sign out{hasSupabaseEnv() ? "" : " (dev)"}
        </button>
      </aside>
      <div className="main">
        <header className="topbar">
          <input placeholder="Search title, company, location…" aria-label="Search matches" />
          <span className="userchip">{uid.slice(0, 8)}…</span>
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
