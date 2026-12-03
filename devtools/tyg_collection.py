"""Capture the in-game COLLECTION screen: every unlocked item's detail panel (name, rarity, effect) and picture.

usage: tyg_collection.py --tab mementos|balls [--out data/collection]
The COLLECTION screen (pause menu or main menu) must already be open on the wanted tab. Hovering a grid cell shows
that item on the right (the keyboard walk was unreliable: the selection jumped). The script scrolls the grid to the
top, hovers a dense set of points (5 columns x every 70 px), keeps each item once (matched by its name strip),
scrolls ~300 px and repeats until the grid stops moving. Per item: <out>/<tab>/<k:03d>_detail.png (name, rarity,
effect) and <k:03d>_model.png (large picture). Read-only screen: only mouse moves and wheel scrolls are sent.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import _common
import cv2
import numpy as np
from tyg.actuation.sendinput import InputDriver
from tyg.capture.wgc import grab
from tyg.ops.killswitch import KillSwitch

COL_X = (213, 353, 493, 633, 773)
# Only rows whose cells are fully visible: clicking a half-visible cell scrolls the grid to show it.
ROW_Y = tuple(range(440, 830, 70))
GRID = (360, 890, 140, 840)        # y0, y1, x0, x1 of the scrolling grid
DETAIL = (660, 960, 1080, 1780)    # name + rarity + effect text
NAME = (690, 740, 1080, 1560)      # name strip inside the full frame
MODEL = (200, 650, 1240, 1720)     # the large rendered item


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tab", required=True)
    ap.add_argument("--out", default="data/collection")
    a = ap.parse_args()
    out = Path(a.out) / a.tab
    out.mkdir(parents=True, exist_ok=True)
    w = _common.require_window(focus=True)
    seen: list[np.ndarray] = []

    def frame() -> np.ndarray:
        return grab(w).image

    def name_key(f: np.ndarray) -> np.ndarray:
        # bright text pixels only: the panel is see-through, so the moving room behind it changes the grey levels
        y0, y1, x0, x1 = NAME
        return (f[y0:y1, x0:x1].max(axis=2) > 150).astype(np.int16)

    def grid(f: np.ndarray) -> np.ndarray:
        y0, y1, x0, x1 = GRID
        return cv2.cvtColor(f[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY).astype(np.float32)

    with KillSwitch() as ks:
        drv = InputDriver(w, ks)
        def wheel(notches: int) -> None:
            # one notch per event: a single large event moves the grid only a little
            for _ in range(abs(notches)):
                drv.scroll(493, 600, 1 if notches > 0 else -1)
                time.sleep(0.08)

        drv.move(493, 600, duration_ms=150)
        wheel(100)  # to the top
        time.sleep(1.0)
        screens, idle = 0, 0
        while screens < 60 and idle < 4:
            screens += 1
            found = 0
            for y in ROW_Y:
                for x in COL_X:
                    drv.click(x, y, move_ms=60)  # a click selects the item (hovering does not)
                    time.sleep(0.4)
                    f = frame()
                    k = name_key(f)
                    if k.mean() < 0.01:  # no name shown
                        continue
                    if any(float(np.abs(k - s).mean()) < 0.02 for s in seen):
                        continue
                    found += 1
                    time.sleep(0.25)  # let the model and text settle, then keep the settled frame
                    f = frame()
                    seen.append(name_key(f))
                    i = len(seen) - 1
                    y0, y1, x0, x1 = DETAIL
                    cv2.imwrite(str(out / f"{i:03d}_detail.png"), f[y0:y1, x0:x1])
                    y0, y1, x0, x1 = MODEL
                    cv2.imwrite(str(out / f"{i:03d}_model.png"), f[y0:y1, x0:x1])
            idle = 0 if found else idle + 1  # screens with nothing new: the end of the grid
            wheel(-3)  # ~90 px, less than one row (140 px)
            time.sleep(1.2)
        print(f"saved {len(seen)} items to {out} ({screens} screens)")


if __name__ == "__main__":
    main()
