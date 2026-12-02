#!/usr/bin/env python3
"""Score independent blind labels against ScoutForge assigned trust states.

Inputs:
  docs/scoutforge/results/blind_labels.json          reviewer labels (blind; id, url, label, reason, apply_ok)
  docs/scoutforge/results/sealed_assigned_states.json builder's sealed assigned states
Output: docs/scoutforge/results/blind_scoring.json + stdout summary.

Definitions (fixed before scoring):
  - strict precision of a state: fraction of its items the reviewer labeled open_vacancy.
    (For closed state: reviewer label 'closed' is the hit.)
  - is-real-job precision: open_vacancy or closed counts as a hit for job-bearing states
    (structured_observed/candidate claim a posting exists, not that it is open).
  - recall: of every item the reviewer labeled open_vacancy, the fraction the system
    surfaced as active_verified (strict) and as active_verified|structured_observed (lenient).
  - uncertain reviewer labels are excluded from precision denominators and reported separately.
"""
import json, math, sys

ROOT = "docs/scoutforge/results/"
import sys as _s
SUF = _s.argv[1] if len(_s.argv) > 1 else ""

def wilson(k, n, z=1.96):
    if n == 0: return (0.0, 0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (p, max(0.0, c - h), min(1.0, c + h))

def main():
    labels = {(i.get("id") or i.get("sample_id")): i for i in json.load(open(ROOT + f"blind_labels{SUF}.json"))}
    sealed = json.load(open(ROOT + f"sealed_assigned_states{SUF}.json"))["items"]
    rows = []
    for s in sealed:
        lab = labels[s["sample_id"]]
        rows.append({"id": s["sample_id"], "url": lab["url"], "state": s["assigned_trust_state"],
                     "label": lab["label"], "apply_ok": lab.get("apply_ok"), "reason": lab.get("reason", "")})
    by_state = {}
    for r in rows: by_state.setdefault(r["state"], []).append(r)

    out = {"n": len(rows), "states": {}, "false_positives": [], "uncertain": [], "recall": {}}
    for state, items in sorted(by_state.items()):
        decided = [r for r in items if r["label"] != "uncertain"]
        unc = [r for r in items if r["label"] == "uncertain"]
        if state == "closed":
            strict_hits = [r for r in decided if r["label"] == "closed"]
        else:
            strict_hits = [r for r in decided if r["label"] == "open_vacancy"]
        real_hits = [r for r in decided if r["label"] in ("open_vacancy", "closed")] if state != "closed" else strict_hits
        fp = [r for r in decided if r["label"] == "not_a_job"]
        closed_miss = [r for r in decided if r["label"] == "closed" and state != "closed"]
        p, lo, hi = wilson(len(strict_hits), len(decided))
        pr, lor, hir = wilson(len(real_hits), len(decided))
        out["states"][state] = {
            "n": len(items), "decided": len(decided),
            "strict_precision": round(p, 4), "strict_ci95": [round(lo, 4), round(hi, 4)],
            "real_job_precision": round(pr, 4), "real_job_ci95": [round(lor, 4), round(hir, 4)],
            "false_positives": len(fp), "closed_missed": len(closed_miss), "uncertain": len(unc),
        }
        for r in fp:
            out["false_positives"].append({"id": r["id"], "state": state, "url": r["url"], "reviewer_reason": r["reason"]})
        for r in unc:
            out["uncertain"].append({"id": r["id"], "state": state, "url": r["url"], "reviewer_reason": r["reason"]})

    open_items = [r for r in rows if r["label"] == "open_vacancy"]
    av = [r for r in open_items if r["state"] == "active_verified"]
    avso = [r for r in open_items if r["state"] in ("active_verified", "structured_observed")]
    out["recall"] = {
        "open_vacancy_items": len(open_items),
        "as_active_verified": len(av), "recall_strict": round(len(av) / max(len(open_items), 1), 4),
        "as_active_or_structured": len(avso), "recall_lenient": round(len(avso) / max(len(open_items), 1), 4),
        "open_by_state": {s: sum(1 for r in open_items if r["state"] == s) for s in sorted(by_state)},
    }
    json.dump(out, open(ROOT + f"blind_scoring{SUF}.json", "w"), indent=1)
    print(json.dumps(out["states"], indent=1))
    print(json.dumps(out["recall"], indent=1))
    print(f"false_positives={len(out['false_positives'])} uncertain={len(out['uncertain'])}")
    for f in out["false_positives"]: print("  FP", f["id"], f["state"], f["url"][:80], "-", f["reviewer_reason"][:90])
    for u in out["uncertain"]: print("  UNC", u["id"], u["state"], u["url"][:80], "-", u["reviewer_reason"][:90])

if __name__ == "__main__":
    main()
