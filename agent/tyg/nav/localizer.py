"""Re-localization against a saved reference view (PLAN.md v4 §5.2).

Summing sent look counts is exact only while the camera never hits a turn limit; a 750-point sweep came back
off by (-9, -30) px. Phase correlation between the current frame and a saved keyframe of the same station
measures the residual image shift, and one small corrective turn removes it (measured: back to 0.3 px).
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from tyg.nav.camera import CameraModel

DEFAULT_ROI = (200, 900, 300, 1600)  # y0, y1, x0, x1: avoids the HUD and the screen edges
# Screen-fixed content (crosshair + hover tooltip) creates a zero-shift correlation peak that competes with the
# real one (seen live 2026-12-01). It is blanked to the image mean in both frames before correlating.
SCREEN_FIXED = (520, 720, 940, 1440)  # y0, y1, x0, x1 (full-res)


def to_gray(frame: np.ndarray) -> np.ndarray:
    g = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return g.astype(np.float32)


@dataclass
class Shift:
    dx_px: float      # how far the current image content moved relative to the reference (+ = right)
    dy_px: float      # (+ = down)
    response: float   # phase-correlation peak (0..1); low = not the same view
    accepted: bool | None = None  # set by measure_consistent; overrides the response threshold

    # Measured 2026-11-30: same view under changed room lighting 0.21, unrelated view 0.004.
    def ok(self, min_response: float = 0.08, max_px: float = 150.0) -> bool:
        if self.accepted is not None:
            return self.accepted
        return self.response >= min_response and abs(self.dx_px) <= max_px and abs(self.dy_px) <= max_px


def _blank_fixed(g: np.ndarray) -> np.ndarray:
    if g.shape[:2] != (1080, 1920):
        return g
    g = g.copy()
    y0, y1, x0, x1 = SCREEN_FIXED
    g[y0:y1, x0:x1] = g.mean()
    return g


def measure(reference: np.ndarray, current: np.ndarray, roi: tuple[int, int, int, int] = DEFAULT_ROI) -> Shift:
    y0, y1, x0, x1 = roi
    a = _blank_fixed(to_gray(reference))[y0:y1, x0:x1]
    b = _blank_fixed(to_gray(current))[y0:y1, x0:x1]
    win = cv2.createHanningWindow((a.shape[1], a.shape[0]), cv2.CV_32F)
    (dx, dy), resp = cv2.phaseCorrelate(a, b, win)
    return Shift(float(dx), float(dy), float(resp))


def measure_consistent(reference: np.ndarray, grab, n: int = 5, gap_s: float = 0.1, sleep=None,
                       min_response: float = 0.025, agree_px: float = 3.0, min_votes: int = 3,
                       roi: tuple[int, int, int, int] = DEFAULT_ROI) -> Shift:
    """Several measurements a moment apart, accepted by majority vote.

    Room lighting flickers: the right view can score only ~0.07, and a flickering light can create a second
    correlation peak, so single frames alternate between two shifts (seen live: (5.3, 1.9) px at 0.066 and
    (-0.4, -0.1) px at 0.135). Unrelated views score ~0.004 with random shifts. The largest group of samples that
    agree within `agree_px` wins if it has >= `min_votes` members and every member has response >= `min_response`.
    Returns the group's median shift with `.accepted` set.
    """
    import time as _t

    samples = []
    for i in range(n):
        if i:
            (sleep or _t.sleep)(gap_s)
        samples.append(measure(reference, grab(), roi=roi))
    best: list[Shift] = []
    for s in samples:
        group = [t for t in samples if abs(t.dx_px - s.dx_px) <= agree_px and abs(t.dy_px - s.dy_px) <= agree_px]
        if len(group) > len(best):
            best = group
    out = Shift(float(np.median([t.dx_px for t in best])), float(np.median([t.dy_px for t in best])),
                float(min(t.response for t in best)))
    out.accepted = len(best) >= min_votes and out.response >= min_response and out.ok(min_response=min_response)
    return out


def correction(shift: Shift, cam: CameraModel | None = None) -> tuple[int, int]:
    """Look counts that move the view back onto the reference (content moved right -> camera turned left)."""
    cam = cam or CameraModel()
    return round(shift.dx_px / cam.px_per_count_x), round(shift.dy_px / cam.px_per_count_y)


# Distinctive parts of the table reference view (full-res boxes x0, y0, x1, y1) for coarse matching.
TABLE_PATCHES = {"machine": (900, 250, 1450, 560), "levelup": (940, 280, 1210, 440), "lever": (1370, 140, 1480, 330),
                 "grid": (600, 560, 1450, 800), "chips": (930, 480, 1200, 560), "balls": (620, 460, 920, 570)}

def roi_patches(roi: tuple[int, int, int, int]) -> dict[str, tuple[int, int, int, int]]:
    """2 x 2 patches (x0, y0, x1, y1) covering a station's fixed-content region (y0, y1, x0, x1)."""
    y0, y1, x0, x1 = roi
    xm, ym = (x0 + x1) // 2, (y0 + y1) // 2
    return {"tl": (x0, y0, xm, ym), "tr": (xm, y0, x1, ym), "bl": (x0, ym, xm, y1), "br": (xm, ym, x1, y1)}


# Generic patches for any station view: a 3 x 2 grid over the frame centre.
GRID_PATCHES = {f"g{i}{j}": (240 + i * 480, 170 + j * 360, 640 + i * 480, 470 + j * 360) for i in range(3) for j in range(2)}


def _quarter(img: np.ndarray) -> np.ndarray:
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (g.shape[1] // 4, g.shape[0] // 4), interpolation=cv2.INTER_AREA)


def coarse_match(ref: np.ndarray, cur: np.ndarray, patches: dict[str, tuple[int, int, int, int]] = TABLE_PATCHES,
                 min_score: float = 0.6, agree_px: float = 24.0) -> Shift | None:
    """Large-offset estimate for a game-driven camera move (hundreds of px), where phase correlation gives false
    peaks (seen live 2026-12-01: response 0.04 with the wrong sign). Each patch of `ref` is searched in the whole
    current frame (quarter-res NCC); the result counts only if the best patch scores >= min_score AND a second
    patch finds the same shift within agree_px. Otherwise None: no guess."""
    r, c = _quarter(ref), _quarter(cur)
    found = []
    for x0, y0, x1, y1 in patches.values():
        t = r[y0 // 4: y1 // 4, x0 // 4: x1 // 4]
        if t.shape[0] > c.shape[0] or t.shape[1] > c.shape[1]:
            continue
        _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(c, t, cv2.TM_CCOEFF_NORMED))
        found.append((score, loc[0] * 4 - x0, loc[1] * 4 - y0))
    found.sort(reverse=True)
    if len(found) < 2 or found[0][0] < min_score:
        return None
    best = found[0]
    for other in found[1:]:
        if abs(other[1] - best[1]) <= agree_px and abs(other[2] - best[2]) <= agree_px:
            return Shift(float(best[1]), float(best[2]), float(best[0]), accepted=True)
    return None


class FeatureMatcher:
    """Which saved view is on screen, and how far off (PLAN.md v4 §5.2: ORB + homography).

    Translation-only matching fails after big game-driven turns (perspective changes) and when parts of a view
    change (padlocked Level Up, chips, Market stock). ORB features + RANSAC homography at half resolution
    recognised every such frame from runs 02-05 (338-628 inliers) and rejected the floor (5), ~100-150 ms.
    The returned Shift is where the keyframe's centre lies in the current frame (full-res px, + = right/down).
    """

    HUD_MASK = (0, 60, 520, 960)        # y0, y1, x0, x1 at half-res: HUD + overlay text
    FIXED_MASK = (255, 365, 465, 725)   # crosshair + small tooltip (screen-fixed)

    def __init__(self, keyframes: dict[str, np.ndarray], n_features: int = 3000, min_inliers: int = 60):
        self.orb = cv2.ORB_create(n_features, fastThreshold=10)
        self.bf = cv2.BFMatcher(cv2.NORM_HAMMING)
        self.min_inliers = min_inliers
        m = np.full((540, 960), 255, np.uint8)
        for y0, y1, x0, x1 in (self.HUD_MASK, self.FIXED_MASK):
            m[y0:y1, x0:x1] = 0
        self.mask = m
        self.kf = {name: self._features(img) for name, img in keyframes.items()}

    def _features(self, img: np.ndarray):
        g = cv2.cvtColor(cv2.resize(img, (960, 540), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        return self.orb.detectAndCompute(g, self.mask)

    def match(self, frame: np.ndarray) -> list[tuple[int, str, Shift | None]]:
        kc, dc = self._features(frame)
        out: list[tuple[int, str, Shift | None]] = []
        for name, (kr, dr) in self.kf.items():
            if dc is None or dr is None or len(kc) < 12:
                out.append((0, name, None))
                continue
            pairs = self.bf.knnMatch(dr, dc, k=2)
            good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
            if len(good) < 12:
                out.append((0, name, None))
                continue
            src = np.float32([kr[m.queryIdx].pt for m in good])
            dst = np.float32([kc[m.trainIdx].pt for m in good])
            h, inl = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
            if h is None:
                out.append((0, name, None))
                continue
            c = cv2.perspectiveTransform(np.float32([[[480, 270]]]), h)[0, 0]
            n = int(inl.sum())
            out.append((n, name, Shift(float(c[0] - 480) * 2, float(c[1] - 270) * 2, n / max(len(good), 1),
                                       accepted=True)))
        return sorted(out, key=lambda r: -r[0])

    def identify(self, frame: np.ndarray) -> tuple[str, Shift] | None:
        """Best view if it has >= min_inliers and clearly beats the runner-up (>= 2x inliers)."""
        ranked = self.match(frame)
        if not ranked or ranked[0][2] is None or ranked[0][0] < self.min_inliers:
            return None
        if len(ranked) > 1 and ranked[1][0] * 2 > ranked[0][0]:
            return None
        return ranked[0][1], ranked[0][2]
