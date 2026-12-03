"""Build the table spot map from labeled hover sweeps (PLAN.md v4 §5.2 StationMap, table part).

usage (dev venv): python -m eval.nbs.spots
  For every labeled tooltip cluster (eval/pbs/tooltip_labels.csv), collect the sweep points whose hover showed
  that title and store the median reference-view position -> knowledge/table_spots.json
  {label: {"u":..., "v":..., "n":..., "pitch_deg":..., "view": "table"}}.
The reference view is the frontal table pose saved as assets/keyframes/table_ref.png.
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.pbs.tooltip import SWEEPS, load_labeled  # noqa: E402

OUT = ROOT / "knowledge" / "table_spots.json"
PITCH_DEG = -30.0  # pitch guess used for the sweeps from the table pose


def index_of(sweep: str) -> dict[int, dict]:
    rows = [json.loads(line) for line in (SWEEPS / sweep / "index.jsonl").read_text().splitlines() if line.strip()]
    return {r["i"]: r for r in rows}


def main() -> None:
    idx_cache: dict[str, dict[int, dict]] = {}
    spots = {}
    for _rep, label, members in load_labeled():
        pts = []
        for m in members:
            sweep, stem = m.split("/")
            idx = idx_cache.setdefault(sweep, index_of(sweep))
            r = idx.get(int(stem))
            if r:
                pts.append((r["u"], r["v"]))
        if pts:
            spots[label] = {"u": statistics.median(p[0] for p in pts), "v": statistics.median(p[1] for p in pts),
                            "n": len(pts), "pitch_deg": PITCH_DEG, "view": "table"}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(sorted(spots.items())), indent=1))
    print(f"{len(spots)} spots -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
