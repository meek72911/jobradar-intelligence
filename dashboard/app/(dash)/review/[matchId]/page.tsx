"use client";
import { useEffect, useState } from "react";
import { apiFetch } from "../../../../lib/supabaseClient";
import { ApprovalGate } from "../../../../components/ApprovalGate";
import { CompetitionBadge } from "../../../../components/ui";
import { WhyPanel } from "../../../../components/WhyPanel";

const tailoringEnabled = process.env.NEXT_PUBLIC_ENABLE_TAILORING !== "false";

export default function Review({ params }: { params: Promise<{ matchId: string }> }) {
  const [matchId, setMatchId] = useState<string | null>(null);
  const [match, setMatch] = useState<any>(null);
  const [state, setState] = useState<"loading" | "error" | "ready">("loading");

  useEffect(() => {
    params.then(({ matchId }) => {
      setMatchId(matchId);
      apiFetch(`/matches/${matchId}`)
        .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then((m) => { setMatch(m); setState("ready"); })
        .catch(() => setState("error"));
    });
  }, [params]);

  if (state === "loading") return <><div className="skel" style={{ height: 120, marginBottom: 12 }} /><div className="skel" style={{ height: 200 }} /></>;
  if (state === "error" || !match || !matchId) {
    return <div className="error">Couldn&apos;t load this match. <a href="/feed">Back to feed</a></div>;
  }

  const p = match.postings ?? {};
  const c = p.companies ?? {};
  const pct = typeof match.score === "number" ? Math.round(match.score * 100) : null;
  const diff = match.tailored_diff_json?.diff ?? match.tailored_diff_json;
  const verified = Array.isArray(diff?.bullets) ? diff.bullets : [];
  const readiness: [string, boolean][] = [
    ["Job verified", p.verification === "VERIFIED"],
    ["Match reviewed", true],
    ...(tailoringEnabled ? [
      ["Resume ready", verified.length > 0],
      ["Resume facts verified", Boolean(match.tailored_diff_json?.fabcheck?.ok ?? verified.length > 0)],
      ["Answers ready", true],
      ["Required fields", Boolean(p.url)],
    ] satisfies [string, boolean][] : []),
    ...(!tailoringEnabled ? [["Official posting available", Boolean(p.url)] as [string, boolean]] : []),
  ];
  const readyCount = readiness.filter(([, ok]) => ok).length;

  return (
    <div>
      <h1 style={{ marginTop: 0 }}>Application Review <span className="muted small">nothing submits until you approve</span></h1>

      <section className="card">
        <p className="kicker">JOB</p>
        <div className="spread">
          <strong style={{ fontSize: 18 }}>{p.title}</strong>
          {pct !== null && <span className="score">{pct}% Match</span>}
        </div>
        <div className="row small muted" style={{ margin: "6px 0" }}>
          <span>{c.name}</span><span>·</span><span>{p.location}</span>
        </div>
        <div className="row"><CompetitionBadge score={c.competition_score} /></div>
        {p.jd_text && (
          <details open={!tailoringEnabled} style={{ marginTop: 10 }}>
            <summary className="small" style={{ cursor: "pointer" }}>{tailoringEnabled ? "Job description" : "What the employer asks for"}</summary>
            <p className="small muted" style={{ whiteSpace: "pre-wrap", maxHeight: 220, overflow: "auto" }}>
              {String(p.jd_text).replace(/<[^>]+>/g, " ").slice(0, 3000)}
            </p>
          </details>
        )}
      </section>

      <section className="card">
        <p className="kicker">APPLICATION REVIEW</p>
        <ApprovalGate
          key={matchId}
          matchId={matchId}
          postingId={match.posting_id}
          postingUrl={p.url ?? null}
          matchStatus={match.status}
          expired={p.verification === "EXPIRED"}
        />
      </section>

      <div className="cols">
        <WhyPanel match={match} />
        <section className="card">
          <p className="kicker">APPLICATION READINESS</p>
          {readiness.map(([label, ok]) => (
            <div key={label} className="spread small" style={{ padding: "4px 0" }}>
              <span className="muted">{label}</span><strong>{ok ? "✓" : "○"}</strong>
            </div>
          ))}
          <p className="small muted">{readyCount}/{readiness.length} ready — {readyCount === readiness.length ? "READY TO REVIEW" : tailoringEnabled ? "run tailoring to complete" : "check the outstanding items"}</p>
        </section>
      </div>

      <div className="cols">
        {tailoringEnabled && (
          <section className="card">
            <p className="kicker">VERIFIED FACTS</p>
            {verified.length === 0 && <p className="muted small">Run tailoring to verify facts against your source resume.</p>}
            <ul>{verified.map((b: string, i: number) => <li key={i} className="small">✓ {b}</li>)}</ul>
          </section>
        )}
        <section className="card">
          <p className="kicker">INTENDED ANSWERS</p>
          <p className="small muted">{tailoringEnabled
            ? "Standard profile answers on file (name, contact, work authorization). Custom questions are answered per role at approval time and stored with the receipt."
            : "Enter the employer’s required answers on its application site. JobRadar records your application after you apply."}</p>
          <p className="small"><strong>Nothing will be submitted until you approve this application.</strong></p>
        </section>
      </div>
    </div>
  );
}
