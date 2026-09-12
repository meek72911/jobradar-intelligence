export function ResumeDiff({ diff }: { diff: any }) {
  const d = diff?.diff ?? diff; // Lane B wraps: {diff, fabcheck}
  if (!d) return <p className="muted">No tailored diff yet — run tailoring.</p>;
  return (
    <div>
      {diff?.fabcheck?.ok && <p className="small muted">✓ fabrication check passed (Lane B gate)</p>}
      {d.summary && <><h3>Summary</h3><p>{d.summary}</p></>}
      {Array.isArray(d.bullets) && (
        <><h3>Bullets</h3>
        <ul>{d.bullets.map((b: string, i: number) => <li key={i}>{b}</li>)}</ul></>
      )}
      {Array.isArray(d.removed) && d.removed.length > 0 && (
        <><h3>Removed</h3>
        <ul>{d.removed.map((b: string, i: number) => <li key={i}><s>{b}</s></li>)}</ul></>
      )}
    </div>
  );
}
