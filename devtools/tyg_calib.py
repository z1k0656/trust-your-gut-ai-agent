"""Measure first-person camera gain: screen-pixel shift per relative mouse count (phase correlation).

usage: tyg_calib.py DX DY   (turns by DX,DY, measures, then turns back)
"""

from __future__ import annotations

import sys
import time

import _common
import cv2
import numpy as np
from tyg.actuation.sendinput import InputDriver
from tyg.capture.wgc import grab
from tyg.ops.killswitch import KillSwitch


def _gray(w):
    img = grab(w).image
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)


def main() -> None:
    dx, dy = int(sys.argv[1]), int(sys.argv[2])
    w = _common.require_window(focus=True)
    with KillSwitch() as ks:
        drv = InputDriver(w, ks)
        a = _gray(w)
        drv.look(dx, dy, duration_ms=200)
        time.sleep(0.6)
        b = _gray(w)
        drv.look(-dx, -dy, duration_ms=200)
        time.sleep(0.6)
        c = _gray(w)
    win = cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F)
    (sx, sy), resp = cv2.phaseCorrelate(a, b, win)
    (rx, ry), resp2 = cv2.phaseCorrelate(a, c, win)
    print(f"turn ({dx},{dy}) -> image shift ({sx:.1f},{sy:.1f}) px, response {resp:.2f}")
    if dx:
        print(f"  px per count x: {sx / dx:.3f}")
    if dy:
        print(f"  px per count y: {sy / dy:.3f}")
    print(f"return residual ({rx:.1f},{ry:.1f}) px, response {resp2:.2f}")


if __name__ == "__main__":
    main()
