"""Hover-only sweep: walk the crosshair over a grid of points from ONE reference frame and save tooltip crops.

Never clicks and never presses keys (look mode only). Used to collect labeled tooltip data and aiming data.

usage: tyg_sweep.py --out DIR --pitch DEG --grid U0:U1:DU,V0:V1:DV [--settle-ms 350] [--stable] [--return]
  The grid is in full-res screen coordinates of the reference frame (the view at the moment the sweep starts).
  Writes DIR/NNNN.png (tooltip region crop) and DIR/index.jsonl ({i, u, v, dx, dy, t}).
  --stable waits (up to 1.5 s) until the tooltip title is identical in 3 consecutive frames >= 100 ms apart, so
  the grow-in animation has finished; the settle time is logged.
  --return turns back to the starting view at the end.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import _common
import cv2
from tyg.actuation.sendinput import InputDriver, InputRefused
from tyg.capture.wgc import FrameStream
from tyg.ops.killswitch import KillSwitch, KillSwitchTripped
from tyg.perception.tooltip import title_key, tooltip_present
from tyg_input import CAM

# Small crosshair tooltip appears right-below the screen centre (FACTS V15). Crop generously.
CROP = (560, 820, 990, 1420)  # y0, y1, x0, x1


def frange(spec: str) -> list[float]:
    a, b, d = (float(v) for v in spec.split(":"))
    n = int(math.floor((b - a) / d + 1e-9)) + 1
    return [a + i * d for i in range(n)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pitch", type=float, default=0.0)
    ap.add_argument("--grid", required=True, help="U0:U1:DU,V0:V1:DV")
    ap.add_argument("--settle-ms", type=float, default=350)
    ap.add_argument("--stable", action="store_true")
    ap.add_argument("--full", action="store_true", help="save the whole frame (JPEG, full res) instead of the tooltip crop")
    ap.add_argument("--return", dest="ret", action="store_true")
    a = ap.parse_args()
    us_spec, vs_spec = a.grid.split(",")
    us, vs = frange(us_spec), frange(vs_spec)
    pts = []
    for j, v in enumerate(vs):  # serpentine order keeps turns short
        row = us if j % 2 == 0 else list(reversed(us))
        pts += [(u, v) for u in row]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pitch = math.radians(a.pitch)
    w = _common.require_window(focus=True)
    cur = (0, 0)
    n = 0
    with KillSwitch() as ks, FrameStream(w) as stream, open(out / "index.jsonl", "a") as idx:
        drv = InputDriver(w, ks)
        try:
            for i, (u, v) in enumerate(pts):
                tgt = CAM.counts_to(u, v, pitch)
                drv.look(tgt[0] - cur[0], tgt[1] - cur[1], duration_ms=80)
                cur = tgt
                t0 = time.perf_counter()
                time.sleep(a.settle_ms / 1000)
                f = stream.latest()  # settle time >> frame interval (54 FPS), so this frame shows the hover
                settled_ms = None
                if a.stable and f is not None:
                    keys, first = [], time.perf_counter()
                    while time.perf_counter() - first < 1.5:
                        f = stream.latest()
                        keys.append((title_key(f.image) if tooltip_present(f.image) else b"none", time.perf_counter()))
                        if len(keys) >= 3 and keys[-1][0] == keys[-2][0] == keys[-3][0] and keys[-1][1] - keys[-3][1] >= 0.1:
                            settled_ms = (keys[-3][1] - t0) * 1000
                            break
                        time.sleep(0.05)
                if f is None:
                    continue
                if a.full:
                    cv2.imwrite(str(out / f"{i:04d}.jpg"), f.image, [cv2.IMWRITE_JPEG_QUALITY, 92])
                else:
                    y0, y1, x0, x1 = CROP
                    cv2.imwrite(str(out / f"{i:04d}.png"), f.image[y0:y1, x0:x1])
                idx.write(json.dumps({"i": i, "u": u, "v": v, "dx": tgt[0], "dy": tgt[1], "t": time.time(), "settled_ms": settled_ms}) + "\n")
                n += 1
            if a.ret:
                drv.look(-cur[0], -cur[1], duration_ms=300)
        except (InputRefused, KillSwitchTripped) as e:
            sys.exit(f"STOPPED after {n} points: {e}")
    print(f"swept {n}/{len(pts)} points -> {out}")


if __name__ == "__main__":
    main()
