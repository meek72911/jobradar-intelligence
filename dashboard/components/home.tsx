"use client";
import { useEffect, useState } from "react";
import { apiFetch } from "../lib/supabaseClient";

export function ago(iso?: string | null): string {
  if (!iso) return "recently";
  const mins = Math.max(1, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${mins}m ago`;
  const h = Math.round(mins / 60);
  if (h < 24) return `${h}h ago`;
  const d = Math.round(h / 24);
  return d === 1 ? "Yesterday" : `${d}d ago`;
}

/* ---------- tiny inline icon set (stroke, currentColor) ---------- */
const PATHS: Record<string, string> = {
  home: "M3 11.5 12 4l9 7.5M5.5 10.5V20h13v-9.5",
  compass: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm3.5-12.5L12 12l-3.5 3.5L12 12l3.5-3.5Z",
  swipe: "M4 7h13l-3-3M20 17H7l3 3",
  check: "M4.5 12.5 10 18 19.5 6.5",
  doc: "M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5",
  mail: "M3 6h18v12H3zM3 7l9 6 9-6",
  target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-4a5 5 0 1 0 0-10 5 5 0 0 0 0 10Zm0-4a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z",
  resume: "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  insights: "M4 20V10M10 20V4M16 20v-8M21 20H3",
  shield: "M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6zM9 12l2 2 4-4",
  flask: "M10 3h4M10 3v6l-5 9a2.4 2.4 0 0 0 2 3.6h10a2.4 2.4 0 0 0 2-3.6l-5-9V3M8 15h8",
  bell: "M6 9a6 6 0 1 1 12 0c0 5 2 6 2 6H4s2-1 2-6ZM10 20a2 2 0 0 0 4 0",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm8-3a8 8 0 0 0-.2-1.7l2-1.5-2-3.4-2.3 1a8 8 0 0 0-2.9-1.7L14.2 2h-4l-.4 2.7a8 8 0 0 0-2.9 1.7l-2.3-1-2 3.4 2 1.5a8 8 0 0 0 0 3.4l-2 1.5 2 3.4 2.3-1a8 8 0 0 0 2.9 1.7l.4 2.7h4l.4-2.7a8 8 0 0 0 2.9-1.7l2.3 1 2-3.4-2-1.5c.1-.6.2-1.1.2-1.7Z",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16Zm10 2-4.3-4.3",
  star: "m12 3 2.7 5.6 6.1.8-4.5 4.2 1.1 6-5.4-3-5.4 3 1.1-6L3.2 9.4l6.1-.8z",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-13v5l3.5 2",
  cal: "M5 5h14v16H5zM5 9h14M9 3v4M15 3v4",
  brief: "M4 8h16v12H4zM9 8V5h6v3M4 13h16",
  send: "M21 3 10 14M21 3l-7 18-4-7-7-4z",
  spark: "M12 3l1.9 5.7L19.5 10l-5.6 1.9L12 17.5l-1.9-5.6L4.5 10l5.6-1.3zM19 16l.9 2.6 2.6.9-2.6.9L19 23l-.9-2.6-2.6-.9 2.6-.9z",
};

export function Icon({ name, size = 17 }: { name: string; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={PATHS[name] ?? PATHS.doc} />
    </svg>
  );
}

/* ---------- score ring (solid color, no gradient) ---------- */
export function ScoreRing({ value, size = 56 }: { value: number; size?: number }) {
  const v = Math.max(0, Math.min(100, Math.round(value)));
  const r = 22;
  const circ = 2 * Math.PI * r;
  const color = v >= 85 ? "var(--accent)" : v >= 70 ? "var(--warn)" : "var(--muted)";
  return (
    <svg width={size} height={size} viewBox="0 0 56 56" role="img" aria-label={`${v} out of 100`}>
      <circle cx="28" cy="28" r={r} fill="none" stroke="var(--border)" strokeWidth="6" />
      <circle
        cx="28"
        cy="28"
        r={r}
        fill="none"
        stroke={color}
        strokeWidth="6"
        strokeLinecap="round"
        strokeDasharray={`${(circ * v) / 100} ${circ}`}
        transform="rotate(-90 28 28)"
      />
      <text x="28" y="27" textAnchor="middle" dominantBaseline="middle" fill="var(--text)" fontSize="13" fontWeight="700" fontFamily="var(--mono)">
        {v}
      </text>
      <text x="28" y="38" textAnchor="middle" fill="var(--faint)" fontSize="8" fontFamily="var(--mono)">
        /100
      </text>
    </svg>
  );
}

/* ---------- shared data helpers (facts only) ---------- */
export function compOf(m: any): number | null {
  const v = m.reasons_json?.competition ?? m.postings?.companies?.competition_score;
  return typeof v === "number" ? v : null;
}

export function compPill(comp: number | null): { label: string; cls: string } {
  if (comp == null) return { label: "N/A", cls: "" };
  if (comp < 0.4) return { label: "LOW COMPETITION", cls: "low" };
  if (comp < 0.7) return { label: "MEDIUM COMPETITION", cls: "mid" };
  return { label: "HIGH COMPETITION", cls: "high" };
}

export function skillChips(m: any, max = 3): { shown: string[]; extra: number } {
  const raw = m.postings?.skills;
  const list = Array.isArray(raw) ? raw.filter((s) => typeof s === "string" && s.trim()) : [];
  if (list.length > 0) return { shown: list.slice(0, max), extra: Math.max(0, list.length - max) };
  const role = m.reasons_json?.role;
  if (typeof role === "string" && role) return { shown: [role], extra: 0 };
  return { shown: [], extra: 0 };
}

export function salaryLine(p: any): string | null {
  if (typeof p.salary === "string" && p.salary.trim()) return p.salary.trim();
  const { salary_min: lo, salary_max: hi } = p;
  if (typeof lo === "number" && typeof hi === "number") return `${compact(lo)}–${compact(hi)}`;
  if (typeof lo === "number") return `${compact(lo)}+`;
  if (typeof hi === "number") return `up to ${compact(hi)}`;
  return null;
}

function compact(n: number): string {
  try {
    return new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 }).format(n);
  } catch {
    return String(n);
  }
}

export function initials(name?: string | null): string {
  if (!name) return "?";
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() || "?";
}

/* ---------- top opportunity card (screenshot style) ---------- */
export function TopOppCard({ match }: { match: any }) {
  const p = match.postings ?? {};
  const c = p.companies ?? {};
  const pct = typeof match.score === "number" ? Math.round(match.score * 100) : null;
  const comp = compOf(match);
  const pill = compPill(comp);
  const chips = skillChips(match, 3);
  const salary = salaryLine(p);
  const [saved, setSaved] = useState(match.status === "saved");

  const toggleSave = async () => {
    const next = saved ? "pending" : "saved";
    try {
      const res = await apiFetch(`/matches/${match.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: next }),
      });
      if (res.ok) setSaved(!saved);
    } catch {
      /* offline: no-op */
    }
  };

  return (
    <article className="opp">
      <div className="opp-main">
        <div className="opp-top">
          <span className="logo-avatar" aria-hidden>
            {initials(c.name)}
          </span>
          <div className="opp-id">
            <div className="opp-coname">
              {c.name ?? "Unknown company"}
              <span className={`comp-pill ${pill.cls}`}>{pill.label}</span>
            </div>
            <strong className="opp-title">{p.title ?? "Untitled role"}</strong>
            <div className="opp-meta small muted">
              {[p.location, salary, (p.posted_at ?? p.first_seen_at) ? `Posted ${ago(p.posted_at ?? p.first_seen_at)}` : null]
                .filter(Boolean)
                .join(" · ") || "Details on review page"}
            </div>
          </div>
          {pct !== null && (
            <div className="opp-score">
              <span className="match-big">{pct}%</span>
              <span className="match-sub">Match</span>
            </div>
          )}
        </div>
        <p className="opp-why">Why you&apos;re competitive</p>
        {chips.shown.length > 0 ? (
          <div className="chips">
            {chips.shown.map((s) => (
              <span key={s} className="chip">
                ✓ {s}
              </span>
            ))}
            {chips.extra > 0 && <span className="chip more">+{chips.extra} more</span>}
          </div>
        ) : (
          <p className="small muted" style={{ margin: "0 0 8px" }}>
            {match.reasons_json?.role ? `Strong ${match.reasons_json.role} overlap` : "Scored by JobFlow matching"}
            {typeof comp === "number" ? ` · competition ${comp.toFixed(2)}` : ""}
          </p>
        )}
        <div className="row" style={{ marginTop: 10 }}>
          <a className="btn-jf-primary" href={`/review/${match.id}`}>
            Review →
          </a>
          <button className="btn-jf-ghost" onClick={toggleSave}>
            {saved ? "Saved ✓" : "▢ Save"}
          </button>
        </div>
      </div>
      {pct !== null && (
        <div className="opp-ring">
          <span className="small muted">Opportunity Score</span>
          <ScoreRing value={pct} />
        </div>
      )}
    </article>
  );
}

/* ---------- swipe preview (functional: skip advances locally) ---------- */
export function SwipePreview({ items }: { items: any[] }) {
  const [idx, setIdx] = useState(0);
  const total = items.length;
  const cur = idx < total ? items[idx] : null;

  const skip = async () => {
    const m = items[idx];
    if (!m) return;
    try {
      await apiFetch(`/matches/${m.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: "skipped", reason: "Skipped from home preview" }),
      });
    } catch {
      /* offline: still advance */
    }
    setIdx((i) => i + 1);
  };

  return (
    <div className="rail-card">
      <div className="rail-head">
        <strong>✦ Ready to Swipe?</strong>
      </div>
      <p className="small muted" style={{ margin: "0 0 10px" }}>
        {total - idx > 0 ? `${total - idx} strong match${total - idx === 1 ? "" : "es"} waiting` : "Deck clear"}
      </p>
      {cur ? (
        <div className="mini-job">
          <div className="opp-top">
            <span className="logo-avatar sm" aria-hidden>
              {initials(cur.postings?.companies?.name)}
            </span>
            <div className="opp-id">
              <strong className="small">{cur.postings?.title ?? "Untitled role"}</strong>
              <div className="small muted">{cur.postings?.companies?.name ?? "Unknown company"}</div>
              <div className="row" style={{ marginTop: 4 }}>
                {typeof cur.score === "number" && <span className="mini-pill ok">{Math.round(cur.score * 100)}% Match</span>}
                <span className={`mini-pill ${compOf(cur) != null && compOf(cur)! < 0.4 ? "ok" : ""}`}>
                  {compPill(compOf(cur)).label}
                </span>
              </div>
              <div className="small muted" style={{ marginTop: 4 }}>
                {[cur.postings?.location, `Posted ${ago(cur.postings?.posted_at ?? cur.postings?.first_seen_at)}`]
                  .filter(Boolean)
                  .join(" · ")}
              </div>
            </div>
          </div>
          <div className="row" style={{ marginTop: 10 }}>
            <button className="btn-jf-ghost" onClick={skip}>
              ← Skip
            </button>
            <a className="btn-jf-primary" href={`/review/${cur.id}`}>
              Review →
            </a>
          </div>
          <p className="small muted" style={{ textAlign: "center", margin: "8px 0 0" }}>
            {idx + 1} / {total}
          </p>
        </div>
      ) : (
        <p className="small muted">No undecided matches. New roles land here automatically.</p>
      )}
      <a className="btn-jf-primary block" href="/swipe" style={{ marginTop: 10 }}>
        Start Swiping →
      </a>
    </div>
  );
}

/* ---------- approval preview (real tailored-detail counts) ---------- */
export function ApprovalPreview({ match, waiting }: { match: any | null; waiting: number }) {
  const [detail, setDetail] = useState<any>(null);
  useEffect(() => {
    if (!match) return;
    apiFetch(`/matches/${match.id}`)
      .then((r) => (r.ok ? r.json() : null))
      .then(setDetail)
      .catch(() => {});
  }, [match]);

  const bullets: any[] = detail?.tailored_diff_json?.diff?.bullets ?? detail?.tailored_diff_json?.bullets ?? [];
  const fab = detail?.tailored_diff_json?.fabcheck ?? detail?.tailored_diff_json?.diff?.fabcheck;

  return (
    <div className="rail-card">
      <div className="rail-head">
        <strong>✅ Needs Your Approval</strong>
        {waiting > 0 && <span className="count-red">{waiting > 99 ? "99+" : waiting}</span>}
      </div>
      {match ? (
        <>
          <p className="small muted" style={{ margin: "0 0 10px" }}>
            {waiting} application{waiting === 1 ? " is" : "s are"} ready for your review.
          </p>
          <div className="mini-job">
            <div className="opp-top">
              <span className="logo-avatar sm" aria-hidden>
                {initials(match.postings?.companies?.name)}
              </span>
              <div className="opp-id">
                <strong className="small">{match.postings?.title ?? "Untitled role"}</strong>
                <div className="small muted">{match.postings?.companies?.name ?? "Unknown company"}</div>
                <div className="row" style={{ marginTop: 4 }}>
                  {typeof match.score === "number" && <span className="mini-pill ok">{Math.round(match.score * 100)}% Match</span>}
                  <span className={`mini-pill ${compOf(match) != null && compOf(match)! < 0.4 ? "ok" : ""}`}>
                    {compPill(compOf(match)).label}
                  </span>
                </div>
              </div>
            </div>
            <ul className="checklist small">
              <li>
                ✓ Resume: {detail ? (bullets.length > 0 ? `${bullets.length} factual change${bullets.length === 1 ? "" : "s"}` : "no changes needed") : "…"}
              </li>
              <li>✓ Facts: {detail ? (fab?.ok === false ? "blocked — see review" : "verified") : "…"}</li>
            </ul>
            <a className="btn-jf-primary block" href={`/review/${match.id}`}>
              Review Application →
            </a>
          </div>
        </>
      ) : (
        <p className="small muted">Nothing waiting. Tailored applications appear here for approval.</p>
      )}
    </div>
  );
}
