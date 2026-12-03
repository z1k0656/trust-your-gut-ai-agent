"""First-person: aim at a sequence of screen points (all measured in ONE screenshot) and click each.

usage: tyg_aimseq.py [--pitch DEG] [--hover-only] X1,Y1 X2,Y2 ...   (full-res client coords from ONE frame)
Every point is converted to an angle relative to that frame (camera model), so the walk is exact.
"""

from __future__ import annotations

import argparse
import math
import sys
import time

import _common
import cv2
from tyg.actuation.sendinput import InputDriver, InputRefused
from tyg.capture.wgc import grab
from tyg.ops.killswitch import KillSwitch, KillSwitchTripped
from tyg_input import CAM


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("points", nargs="+")
    ap.add_argument("--pitch", type=float, default=0.0)
    ap.add_argument("--start", default=None, help="X,Y of the frame point the crosshair is on now (default: frame centre)")
    ap.add_argument("--hover-shots", default=None, help="hover only: save a screenshot per point with this path prefix")
    a = ap.parse_args()
    pitch = math.radians(a.pitch)
    pts = [tuple(float(v) for v in p.split(",")) for p in a.points]
    w = _common.require_window(focus=True)
    cur = (0, 0)  # counts relative to the frame's view
    if a.start:
        sx, sy = (float(v) for v in a.start.split(","))
        cur = CAM.counts_to(sx, sy, pitch)
    with KillSwitch() as ks:
        drv = InputDriver(w, ks)
        try:
            for x, y in pts:
                tgt = CAM.counts_to(x, y, pitch)
                drv.look(tgt[0] - cur[0], tgt[1] - cur[1], duration_ms=120)
                if a.hover_shots:
                    time.sleep(0.6)
                    img = grab(w).image
                    cv2.imwrite(f"{a.hover_shots}_{len(drv.log)}.png", cv2.resize(img, (960, 540)))
                else:
                    time.sleep(0.25)
                    drv.click_here()
                    time.sleep(0.25)
                cur = tgt
        except (InputRefused, KillSwitchTripped) as e:
            sys.exit(f"REFUSED after {len([e for e in drv.log if e.kind == 'click_here'])} clicks: {e}")
    print("clicked", len(pts))


if __name__ == "__main__":
    main()
