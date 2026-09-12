"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";
import { EmptyState } from "../../../components/ui";
import {
  ApprovalPreview,
  Icon,
  ScoreRing,
  SwipePreview,
  TopOppCard,
  ago,
  compOf,
  initials,
} from "../../../components/home";

type State = "loading" | "error" | "ready";

type HomeData = {
  brief: any;
  funnel: any;
  feed: any[];
  resumes: any[];
  inbox: any[];
  profile: any;
};

function isFreshToday(iso?: string | null): boolean {
  if (!iso) return false;
  return Date.now() - new Date(iso).getTime() < 24 * 3600 * 1000;
}

function isFreshWeek(iso?: string | null): boolean {
  if (!iso) return false;
  return Date.now() - new Date(iso).getTime() < 7 * 24 * 3600 * 1000;
}

const PROFILE_FIELDS = [
  "target_roles",
  "locations",
  "seniority",
  "name",
  "headline",
  "years_experience",
  "role_family",
  "remote_mode",
  "employment_type",
  "industries",
  "company_size",
  "selectivity",
];

export default function Home() {
  const [data, setData] = useState<HomeData | null>(null);
  const [state, setState] = useState<State>("loading");

  const load = useCallback(() => {
    setState("loading");
    currentUserId().then(async (uid) => {
      if (!uid) {
        setState("error");
        return;
      }
      const get = (p: string) => apiFetch(p).then((r) => (r.ok ? r.json() : null)).catch(() => null);
      const [brief, funnel, feed, resumes, inbox, profile] = await Promise.all([
        get(`/brief/${uid}`),
        get(`/metrics/funnel/${uid}`),
        get(`/feed/${uid}`),
        get(`/resumes/${uid}`),
        get(`/inbox/${uid}`),
        get(`/profile/${uid}`),
      ]);
      if (!brief && !funnel && !feed) {
        setState("error");
        return;
      }
      setData({
        brief,
        funnel,
        feed: Array.isArray(feed) ? feed : [],
        resumes: Array.isArray(resumes) ? resumes : [],
        inbox: Array.isArray(inbox) ? inbox : [],
        profile,
      });
      setState("ready");
    });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const feed = useMemo(() => data?.feed ?? [], [data]);
  const funnel = data?.funnel;
  const brief = data?.brief;

  const actionable = useMemo(
    () => feed.filter((m) => m.status === "pending" || m.status === "saved"),
    [feed]
  );
  const ranked = useMemo(() => [...actionable].sort((a, b) => (b.score ?? 0) - (a.score ?? 0)), [actionable]);
  const top = ranked.slice(0, 3);
  const strong = useMemo(() => feed.filter((m) => typeof m.score === "number" && m.score >= 0.9), [feed]);
  const freshToday = useMemo(
    () => feed.filter((m) => isFreshToday(m.postings?.posted_at ?? m.postings?.first_seen_at)),
    [feed]
  );
  const interviews: number = funnel?.interviews ?? 0;

  /* health — every number derived from real data, never hardcoded */
  const health = useMemo(() => {
    const prof = data?.profile ?? {};
    const filled = PROFILE_FIELDS.filter((f) => {
      const v = prof[f];
      return Array.isArray(v) ? v.length > 0 : v !== null && v !== undefined && v !== "";
    }).length;
    const resumeQuality = Math.round((100 * filled) / PROFILE_FIELDS.length);
    const scored = feed.filter((m) => typeof m.score === "number").slice(0, 10);
    const matchQuality = scored.length ? Math.round((100 * scored.reduce((s, m) => s + m.score, 0)) / scored.length) : 0;
    const approved: number = funnel?.approved ?? 0;
    const submitted: number = funnel?.submitted ?? 0;
    const applicationRate = approved > 0 ? Math.min(100, Math.round((100 * submitted) / approved)) : submitted > 0 ? 100 : 0;
    const responseRate = Math.min(100, Math.round(funnel?.invites_per_100 ?? 0));
    const overall = Math.round((resumeQuality + matchQuality + applicationRate + responseRate) / 4);
    return { overall, resumeQuality, matchQuality, applicationRate, responseRate };
  }, [data?.profile, feed, funnel]);

  const activity = useMemo(() => {
    const rows: { icon: string; kind: string; title: string; sub: string; when: string; ts: number }[] = [];
    for (const m of feed) {
      const p = m.postings ?? {};
      const c = p.companies ?? {};
      const ts = m.updated_at ? new Date(m.updated_at).getTime() : 0;
      if (m.status === "applied")
        rows.push({ icon: "check", kind: "ok", title: "Application submitted", sub: `${p.title ?? "Role"} · ${c.name ?? "?"}`, when: ago(m.updated_at), ts });
      else if (m.tailored_diff_json)
        rows.push({ icon: "spark", kind: "info", title: "Resume tailored", sub: `${p.title ?? "Role"} · ${c.name ?? "?"}`, when: ago(m.updated_at), ts });
    }
    for (const msg of data?.inbox?.slice(0, 6) ?? []) {
      const s = String(msg.parsed_status ?? "Update");
      const low = s.toLowerCase();
      rows.push({
        icon: low.startsWith("interview") ? "cal" : low.startsWith("verif") ? "bell" : low.startsWith("reject") ? "doc" : "mail",
        kind: low.startsWith("interview") ? "ok" : "info",
        title: s,
        sub: String(msg.raw_snippet ?? msg.source_email ?? "").slice(0, 80),
        when: ago(msg.created_at),
        ts: msg.created_at ? new Date(msg.created_at).getTime() : 0,
      });
    }
    return rows.sort((a, b) => b.ts - a.ts).slice(0, 4);
  }, [feed, data?.inbox]);

  const companies = useMemo(() => {
    const counts = new Map<string, { name: string; n: number; fresh: number }>();
    for (const m of feed) {
      const c = m.postings?.companies;
      if (!c?.name) continue;
      const e = counts.get(c.name) ?? { name: c.name, n: 0, fresh: 0 };
      e.n += 1;
      if (isFreshWeek(m.postings?.posted_at ?? m.postings?.first_seen_at)) e.fresh += 1;
      counts.set(c.name, e);
    }
    return [...counts.values()].sort((a, b) => b.n - a.n).slice(0, 3);
  }, [feed]);

  if (state === "loading") {
    return (
      <div className="home-wide" aria-busy="true" aria-label="Loading home dashboard">
        <div className="skel" style={{ height: 30, maxWidth: 340, marginBottom: 8 }} />
        <div className="skel" style={{ height: 14, maxWidth: 420, marginBottom: 16 }} />
        <p className="small muted">Finding fresh opportunities…</p>
        <ul className="small muted" style={{ paddingLeft: 18 }}>
          <li>● Checking job sources</li>
          <li>● Matching your profile</li>
          <li>○ Ranking opportunities</li>
        </ul>
        <div className="stat-grid">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="skel" style={{ height: 96 }} />
          ))}
        </div>
        <div className="home-layout" style={{ marginTop: 12 }}>
          <div className="skel" style={{ height: 280 }} />
          <div className="skel" style={{ height: 280 }} />
        </div>
      </div>
    );
  }

  if (state === "error") {
    return (
      <div className="error">
        Home failed to load.{" "}
        <button className="btn" onClick={load}>
          Retry
        </button>
      </div>
    );
  }

  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const firstName = data?.profile?.name ? String(data.profile.name).split(" ")[0] : "Meek";
  const discovered: number = brief?.checked ?? funnel?.matches ?? feed.length;

  const funnelSteps = [
    { icon: "search", label: "Discovered", value: discovered },
    { icon: "star", label: "Matched", value: funnel?.matches ?? feed.length },
    { icon: "target", label: "Strong", value: brief?.strong ?? strong.length },
    { icon: "check", label: "Approved", value: funnel?.approved ?? 0 },
    { icon: "send", label: "Submitted", value: funnel?.submitted ?? 0 },
    { icon: "cal", label: "Interviews", value: interviews },
  ];

  const resumeLatest = (data?.resumes ?? [])[0];
  const focusRoles: string[] = Array.isArray(data?.profile?.target_roles)
    ? data.profile.target_roles.slice(0, 4)
    : [];

  return (
    <div className="home-wide">
      <div className="home-layout">
        {/* ============ main column ============ */}
        <div className="home-main">
          <h1 className="home-greet">
            {greet}, {firstName} <span aria-hidden>👋</span>
          </h1>
          <p className="muted home-sub">Here are the best opportunities for your profile.</p>

          <section aria-label="Today's snapshot">
            <div className="stat-grid">
              <div className="stat-card">
                <span className="stat-ic blue" aria-hidden><Icon name="brief" /></span>
                <div><div className="stat-val">{freshToday.length || actionable.length}</div>
                <div className="stat-label">New Matches</div>
                <div className="stat-sub ok">{freshToday.length ? `+${freshToday.length} today` : "awaiting review"}</div></div>
              </div>
              <div className="stat-card">
                <span className="stat-ic green" aria-hidden><Icon name="star" /></span>
                <div><div className="stat-val">{brief?.strong ?? strong.length}</div>
                <div className="stat-label">Strong Matches</div>
                <div className="stat-sub ok">90%+ fit</div></div>
              </div>
              <div className="stat-card">
                <span className="stat-ic amber" aria-hidden><Icon name="clock" /></span>
                <div><div className="stat-val">{actionable.length}</div>
                <div className="stat-label">Need Your Review</div>
                <div className="stat-sub warn">{actionable.length ? `${actionable.length} new` : "all clear"}</div></div>
              </div>
              <div className="stat-card">
                <span className="stat-ic violet" aria-hidden><Icon name="cal" /></span>
                <div><div className="stat-val">{interviews}</div>
                <div className="stat-label">Interview Invites</div>
                <div className="stat-sub dim">This week</div></div>
              </div>
            </div>
          </section>

          <section aria-label="Top opportunities">
            <div className="panel">
              <div className="panel-head">
                <div>
                  <strong>✦ Top Opportunities For You</strong>
                  <p className="small muted" style={{ margin: "2px 0 0" }}>Based on your profile, skills and recent activity.</p>
                </div>
                <a href="/feed" className="small link-arrow">View all →</a>
              </div>
              {top.length === 0 ? (
                <EmptyState
                  title={feed.length === 0 ? "No matches yet" : "You're all caught up"}
                  hint={feed.length === 0
                    ? "We're scanning your preferred companies and job sources."
                    : "No strong matches right now. We'll keep watching for new opportunities."}
                />
              ) : (
                top.map((m) => <TopOppCard key={m.id} match={m} />)
              )}
            </div>
          </section>

          <section aria-label="Your funnel">
            <div className="panel">
              <div className="panel-head">
                <strong>↗ Your Job Search Funnel</strong>
                <a href="/tracker" className="small link-arrow">View tracker →</a>
              </div>
              <div className="fsteps">
                {funnelSteps.map((s, i) => (
                  <div key={s.label} className="fstep">
                    <span className="fstep-ic" aria-hidden><Icon name={s.icon} size={15} /></span>
                    <span className="fstep-tx"><span className="small muted">{s.label}</span><strong>{s.value}</strong></span>
                    {i < funnelSteps.length - 1 && <span className="fstep-arrow" aria-hidden>›</span>}
                  </div>
                ))}
              </div>
            </div>
          </section>

          <section aria-label="Resume and companies">
            <div className="duo">
              <div className="panel">
                <strong className="small">▤ Your Resume</strong>
                <p className="small muted" style={{ margin: "2px 0 10px" }}>
                  {resumeLatest ? `${firstName} — ${resumeLatest.variant_key ?? "base"} resume` : "No resume yet"}
                </p>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="small" style={{ color: "var(--accent)" }}>Resume Health</span>
                  <strong className="mono">{health.resumeQuality}</strong>
                </div>
                <div className="bar"><div className="bar-fill" style={{ width: `${health.resumeQuality}%` }} /></div>
                <p className="small muted">
                  Last optimized: {resumeLatest?.created_at ? ago(resumeLatest.created_at) : "—"}
                </p>
                {focusRoles.length > 0 && (
                  <>
                    <p className="small muted" style={{ margin: "8px 0 4px" }}>Focus roles:</p>
                    <div className="chips">
                      {focusRoles.map((r) => <span key={r} className="chip">{r}</span>)}
                    </div>
                  </>
                )}
                <a className="btn-jf-ghost block" href="/resume" style={{ marginTop: 10 }}>Manage Resume</a>
              </div>
              <div className="panel">
                <div className="panel-head">
                  <strong className="small">▦ Target Companies</strong>
                  <a href="/companies" className="small link-arrow">View all →</a>
                </div>
                {companies.length === 0 ? (
                  <p className="small muted">Follow companies to get new-role alerts.</p>
                ) : (
                  <ul className="co-list">
                    {companies.map((c) => (
                      <li key={c.name}>
                        <span className="logo-avatar sm" aria-hidden>{initials(c.name)}</span>
                        <span className="small"><strong>{c.name}</strong><br />
                          <span className="muted">{c.fresh > 0 ? `${c.fresh} new job${c.fresh === 1 ? "" : "s"}` : `${c.n} match${c.n === 1 ? "" : "es"}`}</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </section>
        </div>

        {/* ============ right rail ============ */}
        <aside className="home-rail" aria-label="Insights and actions">
          <div className="rail-card">
            <div className="rail-head"><strong>Job Search Health</strong><a href="/insights" className="link-arrow" aria-label="Open insights">›</a></div>
            <div className="health-wrap">
              <ScoreRing value={health.overall} size={92} />
              <ul className="health-rows">
                <li title="Share of profile fields completed"><span>✦ Resume quality</span><strong className="mono">{health.resumeQuality}</strong></li>
                <li title="Average score of your top matches"><span>✦ Match quality</span><strong className="mono">{health.matchQuality}</strong></li>
                <li title="Submitted ÷ approved applications"><span>✦ Application rate</span><strong className="mono">{health.applicationRate}</strong></li>
                <li title="Interview invites per 100 applications"><span>✦ Response rate</span><strong className="mono">{health.responseRate}</strong></li>
              </ul>
            </div>
          </div>

          <SwipePreview items={ranked} />
          <ApprovalPreview match={ranked[0] ?? null} waiting={actionable.length} />

          <div className="rail-card">
            <div className="rail-head"><strong>🛰 Recent Activity</strong><a href="/tracker" className="small link-arrow">View all →</a></div>
            {activity.length === 0 ? (
              <p className="small muted">Submissions, tailored resumes and recruiter replies will show up here.</p>
            ) : (
              <ul className="activity">
                {activity.map((a, i) => (
                  <li key={`${a.title}-${i}`}>
                    <span className={`act-ic ${a.kind}`} aria-hidden><Icon name={a.icon} size={14} /></span>
                    <span className="small"><strong>{a.title}</strong><br /><span className="muted">{a.sub}</span></span>
                    <span className="small muted act-when">{a.when}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {compOf(ranked[0]) == null && actionable.length === 0 && (
            <div className="rail-card">
              <strong className="small">No matches yet</strong>
              <p className="small muted">We&apos;re scanning your preferred companies and job sources.</p>
              <button className="btn-jf-ghost block" onClick={() => window.location.reload()}>Refresh Discovery</button>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
