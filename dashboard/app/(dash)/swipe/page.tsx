"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch, currentUserId } from "../../../lib/supabaseClient";
import { CompetitionBadge } from "../../../components/ui";

/** Swipe: one job per screen. ← skip · → review · ↑ save · ↓ details. Right never submits. */
export default function Swipe() {
  const [items, setItems] = useState<any[]>([]);
  const [i, setI] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "done" | "error">("loading");
  const touch = useRef<{ x: number; y: number } | null>(null);
  const router = useRouter();
  const idx = useRef(0);
  idx.current = i;

  useEffect(() => {
    currentUserId().then((uid) => {
      if (!uid) return;
      apiFetch(`/feed/${uid}`)
        .then((r) => { if (!r.ok) throw new Error(); return r.json(); })
        .then((d: any[]) => {
          const q = d.filter((m) => m.status === "pending" || m.status === "saved");
          setItems(q);
          setState(q.length ? "ready" : "done");
        })
        .catch(() => setState("error"));
    });
  }, []);

  const act = useCallback(async (kind: "skip" | "review" | "save" | "details") => {
    const m = items[idx.current];
    if (!m) return;
    if (kind === "review" || kind === "details") {
      router.push(`/review/${m.id}`);
      return;
    }
    if (kind === "save") {
      await apiFetch(`/matches/${m.id}`, { method: "PATCH", body: JSON.stringify({ status: "saved" }) }).catch(() => null);
    } else {
      await apiFetch(`/matches/${m.id}`, { method: "PATCH", body: JSON.stringify({ status: "skipped", reason: "Swiped left" }) }).catch(() => null);
    }
    const ni = idx.current + 1;
    if (ni >= items.length) setState("done");
    else setI(ni);
  }, [items, router]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowLeft") act("skip");
      else if (e.key === "ArrowRight") act("review");
      else if (e.key === "ArrowUp") { e.preventDefault(); act("save"); }
      else if (e.key === "ArrowDown") act("details");
      else if (e.key === "s" || e.key === "S") act("save");
      else if (e.key === "r" || e.key === "R" || e.key === "Enter") act("review");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [act]);

  if (state === "loading") return <div className="skel" style={{ height: 300 }} />;
  if (state === "error") return <div className="error">Swipe failed to load.</div>;
  if (state === "done") return <div className="empty"><strong>Deck clear.</strong><p className="small">No more undecided matches. New roles land here automatically.</p></div>;

  const m = items[i];
  const p = m.postings ?? {};
  const c = p.companies ?? {};
  const pct = typeof m.score === "number" ? Math.round(m.score * 100) : null;

  return (
    <div className="swipe-wrap">
      <p className="muted small">{i + 1} / {items.length} strong matches</p>
      <div
        className="card swipe-card"
        onTouchStart={(e) => { const t = e.touches[0]; touch.current = { x: t.clientX, y: t.clientY }; }}
        onTouchEnd={(e) => {
          if (!touch.current) return;
          const t = e.changedTouches[0];
          const dx = t.clientX - touch.current.x, dy = t.clientY - touch.current.y;
          touch.current = null;
          if (Math.abs(dx) < 40 && Math.abs(dy) < 40) return;
          if (Math.abs(dx) > Math.abs(dy)) act(dx < 0 ? "skip" : "review");
          else if (dy < 0) act("save");
          else act("details");
        }}
      >
        <div className="spread"><strong style={{ fontSize: 20 }}>{p.title}</strong>{pct !== null && <span className="score">{pct}% FIT</span>}</div>
        <p className="muted">{c.name} · {p.location}</p>
        <div className="row"><CompetitionBadge score={c.competition_score} /></div>
        <p className="small muted">WHY YOU FIT</p>
        <ul>{(m.reasons_json?.role ? [`Role: ${m.reasons_json.role}`] : ["Scored by JobFlow matching"]).map((t: string) => <li key={t} className="small">{t}</li>)}</ul>
        <div className="swipe-hint small"><span>← SKIP</span><span>↑ SAVE</span><span>↓ DETAILS</span><span>REVIEW →</span></div>
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        <button className="btn danger" onClick={() => act("skip")}>Skip</button>
        <button className="btn" onClick={() => act("save")}>Save</button>
        <button className="btn primary" onClick={() => act("review")}>Review →</button>
      </div>
      <p className="muted small">Right swipe prepares an application package — it never submits. Approval stays mandatory.</p>
    </div>
  );
}
