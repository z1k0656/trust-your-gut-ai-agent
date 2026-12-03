"""Walking in the room: where the character stands relative to the table spot (FACTS V81-V84).

The station views (table, Market, board...) assume the character stands on one spot, the one the game puts it on
at the start of a day. Walking (W/A/S/D) moves it; turning the camera back with the localizer only fixes the
angle. This module measures the position error from parallax in the table view, after the camera angle has been
matched to the table keyframe:

- the betting grid is near (~0.8 m), the TV unit behind the wheel is far (~2.5 m). A sideways step shifts the near
  grid much more than the far TV; a turn shifts both the same. So (near shift - far shift) measures the sideways
  error, independent of the remaining angle error;
- the grid's scale against the keyframe measures the distance (>1: too close).

Both are measured by normalised cross-correlation at half resolution, the grid at several scales.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from tyg.nav.camera import CameraModel

# Boxes (x0, y0, x1, y1) in the full-res table keyframe (assets/keyframes/table_ref.png).
# Near landmark: the machine (Level Up, Bet Limit, chips, ~1.2 m). The betting grid was tried first: it scored only
# 0.56-0.68 and slid off the bottom of the screen after a 250 ms step forward (cal 2026-12-03).
# Narrowed to the Level Up / Bet Limit display and the chips (run47 Endless: the Surgery Kit's tools in the lever
# tray and a Showdown message cut the wider box's score from 0.55 to 0.44).
NEAR_BOX = (930, 260, 1215, 560)
FAR_BOX = (850, 60, 1230, 130)     # TV unit (hazard-striped box under the screen)
# 0.70 ... 1.30, includes 1.00. A kick pushes the character back: one trip ended ~1 m behind the spot (scale < 0.86).
# Down to 0.56: entering Endless leaves the character where the chain was clicked, ~1.5 m back (run41 day 11).
NEAR_SCALES = tuple(round(0.56 + 0.02 * i, 2) for i in range(38))
SEARCH_PX = 320                    # full-res search radius around the keyframe position


def counts_180(cam: CameraModel) -> int:
    """Mouse counts for a half turn (camera model: 0.823 px/count at f = 935 px -> 3570)."""
    return round(math.pi / cam.rad_per_count_yaw)


@dataclass
class SpotError:
    lateral_px: float  # near shift - far shift (full-res px); + = the near grid sits right of the far TV
    scale: float       # near grid scale vs the keyframe; > 1 = standing too close
    near_score: float
    far_score: float
    near_dx: float = 0.0
    far_dx: float = 0.0

    @property
    def found(self) -> bool:
        return self.near_score >= 0.45 and self.far_score >= 0.45

    @property
    def near_only(self) -> bool:
        """The near landmark is clear but the far one is not (far off the spot): distance can still be fixed."""
        return self.near_score >= 0.45 and not self.found

    def close(self, lat_tol: float, scale_tol: float) -> bool:
        return abs(self.lateral_px) <= lat_tol and abs(self.scale - 1.0) <= scale_tol

    def as_dict(self) -> dict:
        return {"lat": round(self.lateral_px, 1), "scale": round(self.scale, 3), "near": round(self.near_score, 2),
                "far": round(self.far_score, 2), "near_dx": round(self.near_dx), "far_dx": round(self.far_dx)}


def _gray_half(img: np.ndarray) -> np.ndarray:
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (g.shape[1] // 2, g.shape[0] // 2), interpolation=cv2.INTER_AREA)


def _find(ref: np.ndarray, cur: np.ndarray, box: tuple[int, int, int, int],
          scales: tuple[float, ...]) -> tuple[float, float, float]:
    """Best (score, dx_px, scale) of the keyframe box in the current frame (both half-res gray); dx is the shift of
    the box centre in full-res px."""
    x0, y0, x1, y1 = (v // 2 for v in box)
    tpl = ref[y0:y1, x0:x1]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    r = SEARCH_PX // 2
    best = (-1.0, 0.0, 1.0)
    for s in scales:
        t = tpl if s == 1.0 else cv2.resize(tpl, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        th, tw = t.shape
        sx0, sy0 = max(int(cx - tw / 2 - r), 0), max(int(cy - th / 2 - r), 0)
        sx1, sy1 = min(int(cx + tw / 2 + r), cur.shape[1]), min(int(cy + th / 2 + r), cur.shape[0])
        win = cur[sy0:sy1, sx0:sx1]
        if win.shape[0] < th or win.shape[1] < tw:
            continue
        _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(win, t, cv2.TM_CCOEFF_NORMED))
        if score > best[0]:
            best = (float(score), (sx0 + loc[0] + tw / 2 - cx) * 2, float(s))
    return best


def measure(ref: np.ndarray, cur: np.ndarray, near: tuple[int, int, int, int] = NEAR_BOX) -> SpotError:
    """Position error of the current table-view frame against the table keyframe (camera angle already matched)."""
    r, c = _gray_half(ref), _gray_half(cur)
    ns, ndx, nscale = _find(r, c, near, NEAR_SCALES)
    fs, fdx, _ = _find(r, c, FAR_BOX, (1.0,))
    return SpotError(ndx - fdx, nscale, ns, fs, ndx, fdx)


@dataclass
class Gains:
    """Key-hold time per unit of error (devtools/tyg_vent.py cal, 2026-12-03, machine patch): D/A 120 ms moved the
    lateral error -32/+28 px, 250 ms -116/+114 px (movement accelerates, so short taps move less per ms); W/S 120 ms
    changed the scale +0.06/-0.05. Every step and its reverse came back to the same reading."""
    # Movement accelerates, so a hold moves (ms - dead time) x speed: fitted to those two points per axis
    # (a 527 ms W moved the scale +0.40, 2026-12-03 return test). `damp` < 1 aims a little short of the spot.
    lat_dead_ms: float = 74.0
    lat_px_per_ms: float = 0.65
    fwd_dead_ms: float = 55.0
    fwd_scale_per_ms: float = 0.00085
    damp: float = 0.85
    lat_sign: int = -1             # D lowers the lateral error: a positive error is fixed with D, a negative with A
    min_ms: int = 40
    max_ms: int = 700


def correction_keys(e: SpotError, g: Gains, lat_tol: float, scale_tol: float) -> list[tuple[str, int]]:
    """Key presses (key, hold ms) that reduce the error; empty when within tolerance. The sideways error is only
    trusted when both landmarks are found; the distance needs only the near one."""
    keys: list[tuple[str, int]] = []
    if abs(e.lateral_px) > lat_tol and e.found:
        px = abs(e.lateral_px)
        # short taps: 44 ms moved 6 px, 89 ms 24 px (~0.4 px/ms after ~30 ms); longer holds use the fit above
        ms = 30 + g.damp * px / 0.4 if px <= 30 else g.lat_dead_ms + g.damp * px / g.lat_px_per_ms
        left = (e.lateral_px > 0) == (g.lat_sign > 0)
        keys.append(("a" if left else "d", int(min(max(ms, g.min_ms), g.max_ms))))
    if abs(e.scale - 1.0) > scale_tol:
        ms = g.fwd_dead_ms + g.damp * abs(e.scale - 1.0) / g.fwd_scale_per_ms
        keys.append(("s" if e.scale > 1.0 else "w", int(min(max(ms, g.min_ms), g.max_ms))))
    return keys
