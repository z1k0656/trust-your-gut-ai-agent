"""Wheel close-up after a spin (FACTS V19, V48): did the shown bet win, and is a Relaunch charge left?

The centre display shows the current bet (name, stake, Hits, Mult) with a capsule-shaped bar under it: red when the
bet lost, green when it won, dark while the balls still roll. The Relaunch Button (a red dome on an arm, right of
the wheel) is only there while a charge is left; after use the arm retracts. The cursor is free in this view, so
the dome is clicked with the pointer.

The wheel camera is not at a fixed place (run 01 vs run 28: the display moved ~50 px), so both are found by colour
and shape instead of fixed boxes (full-res coordinates; half-res frames are scaled up):
* bar: a solid red or green capsule ~90 x 22 px (fill > 0.75) in the middle of the screen;
* dome: a solid bright-red blob >= 2,500 px (fill > 0.55) in the upper right; the wheel's own red pockets there are
  smaller and hollower (<= ~2,000 px, fill ~0.5).
Measured on run 01 shots (lost + dome; won after relaunch) and run 28 wheel frames (no dome).
"""

from __future__ import annotations

import cv2
import numpy as np

BAR_AREA = (560, 800, 700, 1200)     # y0, y1, x0, x1
DOME_AREA = (120, 600, 1250, 1919)


def _full(frame: np.ndarray) -> np.ndarray:
    """Work on a half-res copy scaled back up: at full resolution the bar's pixel-art texture splits it into pieces
    (runs 30-31: live checks found no bar from day 4 on, while the half-res snapshots of the same spins read fine);
    all thresholds were measured on half-res frames."""
    half = frame if frame.shape[1] == 960 else cv2.resize(frame, (960, 540), interpolation=cv2.INTER_AREA)
    return cv2.resize(half, (1920, 1080), interpolation=cv2.INTER_LINEAR)


def _blobs(mask: np.ndarray, box: tuple[int, int, int, int]):
    y0, y1, x0, x1 = box
    n, _, st, cen = cv2.connectedComponentsWithStats(mask[y0:y1, x0:x1].astype(np.uint8))
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        yield x + x0, y + y0, w, h, a, (float(cen[i][0]) + x0, float(cen[i][1]) + y0)


def _channels(f: np.ndarray):
    return (f[..., 0].astype(np.int16), f[..., 1].astype(np.int16), f[..., 2].astype(np.int16))


def wheel_result(frame: np.ndarray) -> str | None:
    """'lost', 'won' or None (still rolling / not found) for the bet shown in the centre display."""
    f = _full(frame)
    b, g, r = _channels(f)
    masks = {"lost": (r > 150) & (g < 110) & (b < 120), "won": (g > 160) & (g - r > 40) & (g - b > 20)}
    for result, m in masks.items():
        for _x, _y, w, h, a, _c in _blobs(m, BAR_AREA):
            if 70 <= w <= 120 and 14 <= h <= 32 and a / (w * h) > 0.75:
                return result
    return None


def relaunch_dome(frame: np.ndarray) -> tuple[float, float] | None:
    """Centre of the Relaunch Button's red dome (full-res), or None when no charge is left (arm retracted)."""
    f = _full(frame)
    b, g, r = _channels(f)
    best = None
    for _x, _y, w, h, a, c in _blobs((r > 190) & (g < 110) & (b < 110), DOME_AREA):
        if a >= 2500 and a / (w * h) > 0.55 and 50 <= w <= 130 and 40 <= h <= 100:
            if best is None or a > best[0]:
                best = (a, c)
    return None if best is None else best[1]


def relaunch_available(frame: np.ndarray) -> bool:
    return relaunch_dome(frame) is not None
