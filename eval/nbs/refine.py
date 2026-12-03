"""Refine the table spot map from live NBS results (self-calibration).

usage (dev venv): python -m eval.nbs.refine [REPORT.json ...]   (default: all eval/reports/nbs_*.json)
The Aimer tries a fixed offset pattern (tyg.nav.aimer.SPIRAL), so a successful aim with `tries = k` hit at
SPIRAL[k-1] counts away from the predicted point. The median successful offset per spot is folded back into
knowledge/table_spots.json (screen position in the table reference view), and the old file is kept as .bak.
"""

from __future__ import annotations

import glob
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))

from tyg.nav.aimer import SPIRAL  # noqa: E402
from tyg.nav.camera import CameraModel  # noqa: E402

SPOTS = ROOT / "knowledge" / "table_spots.json"
CAM = CameraModel(px_per_count_x=0.823, px_per_count_y=0.845)


def main() -> None:
    files = sys.argv[1:] or sorted(glob.glob(str(ROOT / "eval" / "reports" / "nbs_*.json")))
    spots = json.loads(SPOTS.read_text())
    hits: dict[str, list[tuple[int, int]]] = {}
    for f in files:
        for r in json.loads(Path(f).read_text())["results"]:
            if r["ok"] and 1 <= r["tries"] <= len(SPIRAL):
                hits.setdefault(r["label"], []).append(SPIRAL[r["tries"] - 1])
    moved = 0
    for label, offs in hits.items():
        sp = spots.get(label)
        if not sp:
            continue
        ox, oy = statistics.median(o[0] for o in offs), statistics.median(o[1] for o in offs)
        if ox == 0 and oy == 0:
            continue
        pitch = math.radians(sp["pitch_deg"])
        bx, by = CAM.counts_to(sp["u"], sp["v"], pitch)
        u, v = CAM.project((bx + ox) * CAM.rad_per_count_yaw, (by + oy) * CAM.rad_per_count_pitch, pitch)
        sp["u"], sp["v"] = round(u, 1), round(v, 1)
        sp["refined_from"] = len(offs)
        moved += 1
    SPOTS.with_suffix(".json.bak").write_text(SPOTS.read_text())
    SPOTS.write_text(json.dumps(spots, indent=1))
    print(f"{len(hits)} spots with live hits from {len(files)} reports; {moved} moved -> {SPOTS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
