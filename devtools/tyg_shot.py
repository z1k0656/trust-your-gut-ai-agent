"""Capture the game's client area to an image.

usage: tyg_shot.py [--out PATH] [--scale 0.5] [--grid STEP]
--grid draws a labelled coordinate grid (client pixels) to help pick click targets.
"""

from __future__ import annotations

import argparse
import time

import _common
import cv2
from tyg.capture.wgc import grab


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--grid", type=int, default=0)
    a = ap.parse_args()

    w = _common.require_window()
    f = grab(w)
    img = f.image
    if a.grid:
        img = img.copy()
        h, wd = img.shape[:2]
        for x in range(0, wd, a.grid):
            cv2.line(img, (x, 0), (x, h), (0, 255, 255), 1)
            cv2.putText(img, str(x), (x + 2, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1)
        for y in range(0, h, a.grid):
            cv2.line(img, (0, y), (wd, y), (0, 255, 255), 1)
            cv2.putText(img, str(y), (2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1)
    if a.scale != 1.0:
        img = cv2.resize(img, None, fx=a.scale, fy=a.scale, interpolation=cv2.INTER_AREA)
    out = a.out or str(_common.ROOT / "data" / "shots" / f"shot_{time.strftime('%Y%m%d_%H%M%S')}.png")
    cv2.imwrite(out, img)
    r = w.client_rect()
    print(f"{out}  method={f.method}  client={r.width}x{r.height}@({r.left},{r.top})  saved={img.shape[1]}x{img.shape[0]}  fg={w.is_foreground()}")


if __name__ == "__main__":
    main()
