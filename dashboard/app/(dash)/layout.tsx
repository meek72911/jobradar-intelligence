"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase, currentUserId, hasSupabaseEnv, apiFetch } from "../../lib/supabaseClient";

const GROUP_MAIN = [
  { href: "/home", label: "Home" },
  { href: "/feed", label: "Discover" },
  { href: "/swipe", label: "Swipe" },
  { href: "/approvals", label: "Approvals", badgeKey: "approvals" },
  { href: "/applications", label: "Applications" },
  { href: "/inbox", label: "Inbox", badgeKey: "inbox" },
  { href: "/tracker", label: "Tracker", badgeKey: "interviews" },
];
const GROUP_BUILD = [
  { href: "/resume", label: "Resume" },
  { href: "/companies", label: "Companies" },
  { href: "/insights", label: "Insights" },
];
const GROUP_SYSTEM = [
  { href: "/automation", label: "Automation" },
  { href: "/research", label: "Research" },
  { href: "/notifications", label: "Notifications" },
  { href: "/settings", label: "Settings" },
];

function loadRecent(): string[] {
  try {
    return JSON.parse(window.localStorage.getItem("jf-recent-search") ?? "[]");
  } catch {
    return [];
  }
}

export default function DashLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [uid, setUid] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  const [badges, setBadges] = useState<{ approvals: number; inbox: number; interviews: number }>({
    approvals: 0,
    inbox: 0,
    interviews: 0,
  });
  const [q, setQ] = useState("");
  const [recent, setRecent] = useState<string[]>([]);

  useEffect(() => {
    currentUserId().then((id) => {
      setUid(id);
      setChecked(true);
      if (typeof window !== "undefined") setRecent(loadRecent());
      if (!id) {
        router.replace("/login");
        return;
      }
      apiFetch(`/profile/${id}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((p) => {
          if (!p) router.replace("/onboarding");
        })
        .catch(() => {});
      Promise.all([
        apiFetch(`/feed/${id}`).then((r) => (r.ok ? r.json() : [])).catch(() => []),
        apiFetch(`/inbox/${id}`).then((r) => (r.ok ? r.json() : [])).catch(() => []),
        apiFetch(`/metrics/funnel/${id}`).then((r) => (r.ok ? r.json() : null)).catch(() => null),
      ]).then(([feed, inbox, funnel]) => {
        const list = Array.isArray(feed) ? feed : [];
        setBadges({
          approvals: list.filter((m: any) => m.status === "pending" || m.status === "saved").length,
          inbox: Array.isArray(inbox) ? inbox.length : 0,
          interviews: funnel?.interviews ?? 0,
        });
      });
    });
  }, [router]);

  const signOut = async () => {
    try {
      await supabase().auth.signOut();
    } catch {
      /* dev mode */
    }
    if (typeof window !== "undefined") window.localStorage.removeItem("user_id");
    router.replace("/login");
  };

  const submitSearch = (value: string) => {
    const v = value.trim();
    if (!v) return;
    if (typeof window !== "undefined") {
      const next = [v, ...loadRecent().filter((r) => r !== v)].slice(0, 5);
      window.localStorage.setItem("jf-recent-search", JSON.stringify(next));
      setRecent(next);
    }
    router.push(`/feed?q=${encodeURIComponent(v)}`);
  };

  if (!checked)
    return (
      <div className="content">
        <div className="skel" style={{ height: 84 }} />
      </div>
    );
  if (!uid) return null;

  const badgeFor = (key?: string): number =>
    key === "approvals" ? badges.approvals : key === "inbox" ? badges.inbox : key === "interviews" ? badges.interviews : 0;

  const renderNav = (items: typeof GROUP_MAIN) =>
    items.map((n) => {
      const b = badgeFor((n as any).badgeKey);
      return (
        <a key={n.href} className="navlink" href={n.href}>
          {n.label}
          {b > 0 && <span className="navbadge">{b > 99 ? "99+" : b}</span>}
        </a>
      );
    });

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <a href="/" style={{ color: "inherit", textDecoration: "none" }}>
            JobFlow
          </a>
          <small>apply where you&apos;re competitive</small>
        </div>
        {renderNav(GROUP_MAIN)}
        <div className="navsep" />
        {renderNav(GROUP_BUILD)}
        <div className="navsep" />
        {renderNav(GROUP_SYSTEM)}
        <div className="sysstatus" title="Background workers status">
          <span className="dot" />
          adapters ok
        </div>
        <button className="btn small" onClick={signOut} style={{ margin: 10 }}>
          Sign out{hasSupabaseEnv() ? "" : " (dev)"}
        </button>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="searchwrap">
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") submitSearch(q);
              }}
              placeholder="Search jobs, companies, skills…"
              aria-label="Search jobs, companies, skills"
              list="jf-recent"
            />
            <datalist id="jf-recent">
              {recent.map((r) => (
                <option key={r} value={r} />
              ))}
            </datalist>
          </div>
          <span className="userchip">{uid.slice(0, 8)}…</span>
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
