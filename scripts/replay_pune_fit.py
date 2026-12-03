"""Replay the frozen Pune role-fit spot check; reads no live data and writes nothing."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.workers.matching import score_posting


def main() -> None:
    fixture = ROOT / "backend/tests/fixtures/pune_profile_replay.json"
    data = json.loads(fixture.read_text(encoding="utf-8"))
    now = datetime.fromisoformat(data["as_of"])
    rows = []
    for case in data["cases"]:
        result = score_posting(case["posting"], data["profile"], now=now)
        rows.append((case["id"], case["label"], result["score"] if result else None))

    for key, label, score in sorted(
        rows, key=lambda row: (row[2] is None, -(row[2] or 0), row[0])
    ):
        print(f"{score if score is not None else 'filtered':>8}  {label:<11} {key}")

    for label in ("positive", "negative", "conditional"):
        group = [score for _, row_label, score in rows if row_label == label]
        print(
            f"{label} surfaced: {sum(score is not None for score in group)}/{len(group)}"
        )


if __name__ == "__main__":
    main()
