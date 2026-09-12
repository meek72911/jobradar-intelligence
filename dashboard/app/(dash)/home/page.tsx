"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";
import { EmptyState } from "../../../components/ui";
import { FunnelStrip, TopOppCard, ago } from "../../../components/home";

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

  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const name = data?.profile?.name ? `, ${String(data.profile.name).split(" ")[0]}` : "";

  const feed = useMemo(() => data?.feed ?? [], [data]);
  const funnel = data?.funnel;
  const brief = data?.brief;

  const actionable = useMemo(
    () => feed.filter((m) => m.status === "pending" || m.status === "saved"),
    [feed]
  );
  const top = useMemo(
    () =>
      [...actionable]
        .sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
        .slice(0, 3),
    [actionable]
  );
  const strong = useMemo(() => feed.filter((m) => typeof m.score === "number" && m.score >= 0.9), [feed]);
  const freshToday = useMemo(
    () => feed.filter((m) => isFreshToday(m.postings?.posted_at ?? m.postings?.first_seen_at)),
    [feed]
  );
  const interviews: number = funnel?.interviews ?? 0;

  const activity = useMemo(() => {
    const rows: { icon: string; title: string; sub: string; when: string; ts: number }[] = [];
    for (const m of feed) {
      const p = m.postings ?? {};
      const c = p.companies ?? {};
      const ts = m.updated_at ? new Date(m.updated_at).getTime() : 0;
      if (m.status === "applied")
        rows.push({ icon: "✓", title: "Application submitted", sub: `${p.title ?? "Role"} · ${c.name ?? "?"}`, when: ago(m.updated_at), ts });
      else if (m.tailored_diff_json)
        rows.push({ icon: "✦", title: "Resume tailored", sub: `${p.title ?? "Role"} · ${c.name ?? "?"}`, when: ago(m.updated_at), ts });
    }
    for (const msg of data?.inbox?.slice(0, 6) ?? []) {
      const s = String(msg.parsed_status ?? "Update");
      const icon = s.toLowerCase().startsWith("interview") ? "📅" : s.toLowerCase().startsWith("reject") ? "✕" : "💬";
      rows.push({
        icon,
        title: s,
        sub: String(msg.raw_snippet ?? msg.source_email ?? "").slice(0, 80),
        when: ago(msg.created_at),
        ts: msg.created_at ? new Date(msg.created_at).getTime() : 0,
      });
    }
    return rows.sort((a, b) => b.ts - a.ts).slice(0, 5);
  }, [feed, data?.inbox]);

  const companies = useMemo(() => {
    const counts = new Map<string, { name: string; n: number }>();
    for (const m of feed) {
      const c = m.postings?.companies;
      if (!c?.name) continue;
      const e = counts.get(c.name) ?? { name: c.name, n: 0 };
      e.n += 1;
      counts.set(c.name, e);
    }
    return [...counts.values()].sort((a, b) => b.n - a.n).slice(0, 4);
  }, [feed]);

  if (state === "loading") {
    return (
      <div aria-busy="true" aria-label="Loading home dashboard">
        <div className="skel" style={{ height: 28, maxWidth: 320, marginBottom: 8 }} />
        <div className="skel" style={{ height: 14, maxWidth: 420, marginBottom: 16 }} />
        <p className="small muted">Finding fresh opportunities…</p>
        <ul className="small muted" style={{ paddingLeft: 18 }}>
          <li>● Checking job sources</li>
          <li>● Matching your profile</li>
          <li>○ Ranking opportunities</li>
        </ul>
        <div className="kpis">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="skel" style={{ height: 84 }} />
          ))}
        </div>
        <div className="skel" style={{ height: 160 }} />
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

  const discovered: number = brief?.checked ?? funnel?.matches ?? feed.length;
  const funnelSteps = [
    { label: "Discovered", value: discovered },
    { label: "Matched", value: funnel?.matches ?? feed.length },
    { label: "Strong", value: brief?.strong ?? strong.length },
    { label: "Approved", value: funnel?.approved ?? 0 },
    { label: "Submitted", value: funnel?.submitted ?? 0 },
    { label: "Interviews", value: interviews },
  ];

  const nextSwipe = actionable
    .filter((m) => !top.includes(m))
    .sort((a, b) => (b.score ?? 0) - (a.score ?? 0))[0] ?? actionable[0];
  const nextApproval = actionable[0];
  const resumeLatest = (data?.resumes ?? [])[0];

  return (
    <div>
      <h1 style={{ marginTop: 0, marginBottom: 4 }}>
        {greet}
        {name} <span aria-hidden>👋</span>
      </h1>
      <p className="muted" style={{ marginTop: 0 }}>
        Your job search is running.{" "}
        <strong style={{ color: "var(--text)" }}>
          {freshToday.length} new · {actionable.length} awaiting review
          {interviews > 0 ? ` · ${interviews} interview update${interviews === 1 ? "" : "s"}` : ""}
        </strong>
      </p>

      {/* Today's snapshot */}
      <section aria-label="Today's snapshot">
        <div className="kpis">
          <div className="kpi">
            <div className="label">New matches</div>
            <div className="value">{freshToday.length || actionable.length}</div>
            <div className="delta">{freshToday.length ? "+ today" : "awaiting review"}</div>
          </div>
          <div className="kpi">
            <div className="label">Strong matches</div>
            <div className="value">{brief?.strong ?? strong.length}</div>
            <div className="delta">90%+ fit</div>
          </div>
          <div className="kpi">
            <div className="label">Approvals</div>
            <div className="value">{actionable.length}</div>
            <div className="delta">{actionable.length ? "ready to review" : "all clear"}</div>
          </div>
          <div className="kpi">
            <div className="label">Interviews</div>
            <div className="value">{interviews}</div>
            <div className="delta">this week</div>
          </div>
        </div>
      </section>

      {/* Top opportunities */}
      <section aria-label="Top opportunities">
        <div className="sec-head">
          <h2>Top opportunities for you</h2>
          <a href="/feed" className="small">
            View all →
          </a>
        </div>
        <p className="small muted" style={{ marginTop: -6 }}>
          Based on fit, freshness and competition.
        </p>
        {top.length === 0 ? (
          <EmptyState
            title={feed.length === 0 ? "No matches yet" : "You're all caught up"}
            hint={
              feed.length === 0
                ? "We're scanning your preferred companies and job sources."
                : "No strong matches right now. We'll keep watching for new opportunities."
            }
          />
        ) : (
          top.map((m) => <TopOppCard key={m.id} match={m} />)
        )}
      </section>

      {/* Swipe + approvals previews */}
      <section aria-label="Act on opportunities">
        <div className="cols">
          <div className="card">
            <p className="kicker">Ready to swipe?</p>
            {nextSwipe ? (
              <>
                <strong>{nextSwipe.postings?.title ?? "Untitled role"}</strong>
                <p className="small muted" style={{ margin: "4px 0 12px" }}>
                  {typeof nextSwipe.score === "number" ? `${Math.round(nextSwipe.score * 100)}% match · ` : ""}
                  {actionable.length} strong job{actionable.length === 1 ? "" : "s"} waiting
                </p>
                <a className="btn primary" href="/swipe" style={{ textDecoration: "none" }}>
                  Start swiping →
                </a>
              </>
            ) : (
              <>
                <strong>Deck clear</strong>
                <p className="small muted">No undecided matches. New roles land here automatically.</p>
              </>
            )}
          </div>
          <div className="card">
            <p className="kicker">Needs your approval</p>
            {nextApproval ? (
              <>
                <strong>{nextApproval.postings?.title ?? "Untitled role"}</strong>
                <p className="small muted" style={{ margin: "4px 0" }}>
                  {nextApproval.postings?.companies?.name ?? "Unknown company"}
                  {typeof nextApproval.score === "number" ? ` · ${Math.round(nextApproval.score * 100)}% match` : ""}
                </p>
                <p className="small muted" style={{ margin: "0 0 12px" }}>
                  {actionable.length} application{actionable.length === 1 ? " is" : "s are"} ready. Nothing submits
                  until you approve.
                </p>
                <a className="btn" href="/approvals" style={{ textDecoration: "none" }}>
                  Review →
                </a>
              </>
            ) : (
              <>
                <strong>Nothing waiting</strong>
                <p className="small muted">Tailored applications will appear here for approval.</p>
              </>
            )}
          </div>
        </div>
      </section>

      {/* Activity + funnel */}
      <section aria-label="Recent activity">
        <div className="sec-head">
          <h2>Recent activity</h2>
          <a href="/tracker" className="small">
            Tracker →
          </a>
        </div>
        {activity.length === 0 ? (
          <EmptyState title="No activity yet" hint="Submissions, tailored resumes and recruiter replies will show up here." />
        ) : (
          <div className="card" style={{ padding: "6px 16px" }}>
            {activity.map((a, i) => (
              <div
                key={`${a.title}-${i}`}
                className="small"
                style={{ padding: "10px 0", borderTop: i === 0 ? "none" : "1px solid var(--border)" }}
              >
                <span aria-hidden>{a.icon} </span>
                <strong>{a.title}</strong> <span className="muted">· {a.when}</span>
                <br />
                <span className="muted">{a.sub}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      <section aria-label="Your funnel">
        <div className="sec-head">
          <h2>Your funnel</h2>
          <a href="/tracker" className="small">
            Details →
          </a>
        </div>
        <FunnelStrip steps={funnelSteps} />
        {funnel && (
          <p className="small muted">
            Invites / 100: <strong style={{ color: "var(--text)" }}>{funnel.invites_per_100 ?? 0}</strong>
            {" · "}Response-driven, computed from real outcomes only.
          </p>
        )}
      </section>

      {/* Resume + companies */}
      <section aria-label="Resume and companies">
        <div className="cols">
          <div className="card">
            <p className="kicker">Your resume</p>
            {resumeLatest ? (
              <>
                <strong>
                  {(resumeLatest.variant_key ?? "base")} · v{resumeLatest.version ?? "?"}
                </strong>
                <p className="small muted">Powers the entire matching engine.</p>
              </>
            ) : (
              <p className="small muted">No resume yet — matching starts once you upload one.</p>
            )}
            <a className="btn" href="/resume" style={{ textDecoration: "none" }}>
              Manage resume
            </a>
          </div>
          <div className="card">
            <p className="kicker">Target companies</p>
            {companies.length === 0 ? (
              <p className="small muted">Follow companies to get new-role alerts.</p>
            ) : (
              <ul className="small" style={{ margin: "0 0 12px", paddingLeft: 18 }}>
                {companies.map((c) => (
                  <li key={c.name}>
                    {c.name} <span className="muted">· {c.n} match{c.n === 1 ? "" : "es"}</span>
                  </li>
                ))}
              </ul>
            )}
            <a className="btn" href="/companies" style={{ textDecoration: "none" }}>
              View companies →
            </a>
          </div>
        </div>
      </section>
    </div>
  );
}
