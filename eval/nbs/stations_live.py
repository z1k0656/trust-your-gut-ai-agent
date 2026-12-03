"""Live hover check of fixed station targets (HOVER ONLY: never clicks, never presses keys).

usage (runtime venv, camera at the table view): python -m eval.nbs.stations_live [--reps 3]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))
sys.path.insert(0, str(ROOT / "devtools"))

import _common  # noqa: E402
from tyg.actuation.sendinput import InputDriver  # noqa: E402
from tyg.capture.wgc import FrameStream  # noqa: E402
from tyg.nav.aimer import Aimer  # noqa: E402
from tyg.nav.camera import CameraModel  # noqa: E402
from tyg.nav.stations import StationMap, relocalize  # noqa: E402
from tyg.ops.killswitch import KillSwitch  # noqa: E402
from tyg.perception.tooltip import TooltipReader  # noqa: E402

CAM = CameraModel(px_per_count_x=0.823, px_per_count_y=0.845)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # unknown-glyph marker is U+FFFD
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=3)
    a = ap.parse_args()
    targets = json.loads((ROOT / "knowledge" / "station_targets.json").read_text())
    smap = StationMap.load(ROOT / "knowledge" / "stations.json", ROOT / "assets" / "keyframes")
    reader = TooltipReader.from_file(ROOT / "assets" / "glyphs" / "tooltip.npz")
    w = _common.require_window(focus=True)
    out = []
    with KillSwitch() as ks, FrameStream(w) as stream:
        drv = InputDriver(w, ks)
        time.sleep(0.4)

        def grab():
            return stream.latest().image

        def look(dx, dy):
            drv.look(int(dx), int(dy), duration_ms=250)

        relocalize(smap.keyframes["table"], grab, look, CAM)
        by_view: dict[str, list[str]] = {}
        for label, views in targets.items():
            for view in views:
                by_view.setdefault(view, []).append(label)
        for view, labels in sorted(by_view.items(), key=lambda kv: kv[0] != "table"):
            if view != "table":
                smap.goto(view, "table", grab, look, CAM)
            aimer = Aimer(drv, grab, reader, CAM)
            for label in labels:
                t = targets[label][view]
                for _ in range(a.reps):
                    t0 = time.perf_counter()
                    r = aimer.aim(t["u"], t["v"], label, pitch_rad=math.radians(t["pitch_deg"]), click=False)
                    aimer.go_home()
                    out.append({"label": label, "view": view, "ok": r.ok, "tries": r.tries,
                                "ms": round((time.perf_counter() - t0) * 1000), "seen": r.seen[:3]})
                    print(json.dumps(out[-1]))
            if view != "table":
                smap.goto("table", view, grab, look, CAM)
    ok = sum(r["ok"] for r in out)
    print(f"stations: {ok}/{len(out)} ok, first try {sum(r['ok'] and r['tries'] == 1 for r in out)}")


if __name__ == "__main__":
    main()
