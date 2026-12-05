"use client";
import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { supabase, currentUserId, hasSupabaseEnv, apiFetch } from "../../lib/supabaseClient";
import { Icon, initials } from "../../components/home";

const manualMode = process.env.NEXT_PUBLIC_ENABLE_TAILORING === "false";
const QUICK_LINKS = [
  { href: "/feed", label: "Jobs", icon: "compass" },
  { href: "/tracker", label: "Tracker", icon: "target" },
  { href: "/settings", label: "Settings", icon: "gear" },
];
const GROUP_MAIN = [
  { href: "/home", label: "Home", icon: "home" },
  { href: "/feed", label: "Discover", icon: "compass" },
  { href: "/swipe", label: "Swipe", icon: "swipe" },
  { href: "/approvals", label: "Approvals", icon: "check", badgeKey: "approvals", badgeCls: "green" },
  { href: "/applications", label: "Applications", icon: "doc" },
  { href: "/inbox", label: "Inbox", icon: "mail", badgeKey: "inbox", badgeCls: "blue" },
  { href: "/tracker", label: "Tracker", icon: "target" },
];
const GROUP_BUILD = [
  { href: "/resume", label: "Resume", icon: "resume" },
  { href: "/companies", label: "Companies", icon: "grid" },
  { href: "/people", label: "People", icon: "grid" },
  { href: "/insights", label: "Insights", icon: "insights" },
];
const GROUP_SYSTEM = [
  { href: "/automation", label: "Automation", icon: "shield" },
  { href: "/research", label: "Research", icon: "flask" },
  { href: "/notifications", label: "Notifications", icon: "bell", badgeKey: "alerts", badgeCls: "red" },
  { href: "/settings", label: "Settings", icon: "gear" },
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
  const pathname = usePathname();
  const [uid, setUid] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  const [name, setName] = useState<string | null>(null);
  const [badges, setBadges] = useState<{ approvals: number; inbox: number; alerts: number }>({
    approvals: 0,
    inbox: 0,
    alerts: 0,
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
          if (!p) {
            router.replace("/onboarding");
            return;
          }
          if (typeof p.name === "string" && p.name.trim()) setName(p.name.trim().split(" ")[0]);
        })
        .catch(() => {});
      Promise.all([
        apiFetch(`/feed/${id}`).then((r) => (r.ok ? r.json() : [])).catch(() => []),
        apiFetch(`/inbox/${id}`).then((r) => (r.ok ? r.json() : [])).catch(() => []),
      ]).then(([feed, inbox]) => {
        const list = Array.isArray(feed) ? feed : [];
        const mail = Array.isArray(inbox) ? inbox : [];
        const alerts = mail.filter((m: any) => {
          const s = String(m.parsed_status ?? "").toLowerCase();
          return s.startsWith("interview") || s.startsWith("verif");
        }).length;
        setBadges({
          approvals: list.filter((m: any) => m.status === "pending" || m.status === "saved").length,
          inbox: mail.length,
          alerts,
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
    key === "approvals" ? badges.approvals : key === "inbox" ? badges.inbox : key === "alerts" ? badges.alerts : 0;

  const renderNav = (items: typeof GROUP_MAIN) =>
    items.map((n) => {
      const b = badgeFor((n as any).badgeKey);
      const active = pathname === n.href || (n.href === "/home" && pathname === "/");
      return (
        <a key={n.href} className={`navlink${active ? " active" : ""}`} href={n.href} aria-current={active ? "page" : undefined}>
          <Icon name={(n as any).icon ?? "doc"} />
          <span>{n.label}</span>
          {b > 0 && <span className={`navbadge ${(n as any).badgeCls ?? ""}`}>{b > 99 ? "99+" : b}</span>}
        </a>
      );
    });

  return (
    <div className={`shell${manualMode ? " manual-shell" : ""}`}>
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden>✦</span>
          <span>
            <a href="/feed" style={{ color: "inherit", textDecoration: "none" }}>
              JobRadar
            </a>
            {!manualMode && <small>apply where you&apos;re competitive</small>}
          </span>
        </div>
        {manualMode ? <>
          <details className="manual-more" onKeyDown={(event) => {
            if (event.key === "Escape" && event.currentTarget.open) {
              event.currentTarget.open = false;
              event.currentTarget.querySelector("summary")?.focus();
            }
          }}>
            <summary aria-label="Menu"><span className="menu-icon" aria-hidden="true"><i /><i /><i /></span></summary>
            <nav aria-label="Main navigation">
            {renderNav(QUICK_LINKS)}
            <div className="navsep" />
            {renderNav(GROUP_MAIN.filter(({ href }) => href !== "/feed" && href !== "/tracker"))}
            {renderNav(GROUP_BUILD)}
            {renderNav(GROUP_SYSTEM.filter(({ href }) => href !== "/settings"))}
            <button className="btn small" onClick={signOut}>Sign out</button></nav>
          </details>
        </> : <>
        {renderNav(GROUP_MAIN)}
        <div className="navsep" />
        {renderNav(GROUP_BUILD)}
        <div className="navsep" />
        {renderNav(GROUP_SYSTEM)}
        <div className="sysstatus" title="Background workers status">
          <span className="dot" />
          Adapters OK
          <span aria-hidden style={{ marginLeft: "auto" }}>›</span>
        </div>
        <button className="btn small" onClick={signOut} style={{ margin: 10 }}>
          Sign out{hasSupabaseEnv() ? "" : " (dev)"}
        </button>
        </>}
      </aside>
      <div className="main">
        {!manualMode && <header className="topbar">
          <div className="searchwrap">
            <span className="search-ic" aria-hidden><Icon name="search" size={15} /></span>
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
          <div className="top-actions">
            <a href="/notifications" className="iconbtn" aria-label={`Notifications${badges.alerts ? `, ${badges.alerts} alerts` : ""}`}>
              <Icon name="bell" />
              {badges.alerts > 0 && <span className="iconbadge red">{badges.alerts > 9 ? "9+" : badges.alerts}</span>}
            </a>
            <a href="/inbox" className="iconbtn" aria-label="Inbox">
              <Icon name="mail" />
            </a>
            <a href="/settings" className="avatar-chip" aria-label="Account settings">
              <span className="avatar-circ" aria-hidden>{initials(name ?? "Meek").slice(0, 1)}</span>
              <span>{name ?? "Meek"}</span>
              <span aria-hidden className="muted">▾</span>
            </a>
          </div>
        </header>}
        <main className="content content-wide">{children}</main>
      </div>
    </div>
  );
}
