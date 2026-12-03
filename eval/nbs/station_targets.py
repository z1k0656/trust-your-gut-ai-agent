"""Fixed station targets (PAY, LEVER, ...) from labeled hover sweeps -> knowledge/station_targets.json.

usage (dev venv): python -m eval.nbs.station_targets
Each sweep was taken from one station view; positions are reference-view screen points of that view.
Item names (Market stock, inventory) change from day to day and are not stored here.
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.nbs.spots import index_of  # noqa: E402
from eval.pbs.tooltip import load_labeled  # noqa: E402

OUT = ROOT / "knowledge" / "station_targets.json"
FIXED = {"PAY", "LEVER", "Cashback", "Upgrade Bet Limit", "Ring for Reroll?", "Recharge Toggle"}
SWEEP_VIEW = {"machine01": ("table", -30.0), "market01": ("market", -12.0)}


def main() -> None:
    found: dict[tuple[str, str], list[tuple[float, float]]] = {}
    pitch = {}
    for _rep, label, members in load_labeled():
        if label not in FIXED:
            continue
        for m in members:
            sweep, stem = m.split("/")
            sweep = sweep.removesuffix("_tt")
            if sweep not in SWEEP_VIEW:
                continue
            view, p = SWEEP_VIEW[sweep]
            r = index_of(sweep).get(int(stem))
            if r:
                found.setdefault((label, view), []).append((r["u"], r["v"]))
                pitch[view] = p
    out = {}
    for (label, view), pts in sorted(found.items()):
        out.setdefault(label, {})[view] = {"u": statistics.median(p[0] for p in pts),
                                           "v": statistics.median(p[1] for p in pts),
                                           "n": len(pts), "pitch_deg": pitch[view]}
    OUT.write_text(json.dumps(out, indent=1))
    print(f"{len(out)} targets -> {OUT.relative_to(ROOT)}: " + ", ".join(f"{k} {sorted(v)}" for k, v in out.items()))


if __name__ == "__main__":
    main()
