"""Target panel reader (PLAN.md v4 §5.3 LcdReader): spins left, day, cashback and target paid/total, read at the
Market station view, where the panel is fixed on screen (FACTS V11, V21, V22; V56: targets differ per run).

The panel is found by template matching against a reference crop (assets/lcd/panel_ref.png, git-ignored), then
four fields are cut at fixed offsets and read with the glyph engine. Text is bright green (G ~230) on dark green
(G ~30-45). In the TARGET box a progress bar fills from the left: there the text is dark on bright, so a column
that is mostly bright counts as "filled" and its mask is inverted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from tyg.perception.glyphs import UNKNOWN, Glyph, GlyphLibrary, Reading, segment

SEARCH = (100, 760, 1250, 1860)       # y0, y1, x0, x1 in the full frame (Market view)
# Field boxes (y0, y1, x0, x1) relative to the reference template's top-left corner.
FIELDS = {"spins": (67, 93, 80, 260), "day": (104, 121, 42, 120), "cashback": (131, 149, 220, 295),
          "target": (236, 256, 60, 175)}  # text rows ~8..23 of the box; 2-px margins above and below
SPACE_GAP = 6
TEXT_G = 140
# The panel is a texture in the 3D room: the same character's pixels vary between frames (sub-pixel pose,
# perspective), unlike the screen-space HUD/tooltip fonts. Acceptance is by a clear margin over the next-best
# character; validated leave-one-run-out (eval/pbs/lcd.py).
LCD_MIN_SCORE, LCD_MIN_MARGIN = 0.0, 0.25
# The TARGET line has structure that a per-character margin cannot certify on its own (a few training crops carry
# label noise, so a wrong character can come with full confidence): both numbers must be well formed, paid <= total,
# and the total must be a target seen before (FACTS V60). A new total is rejected and the agent keeps its tracking.
TARGET_MIN_MARGIN = 0.05
# Day 10 is 75M in runs 20-21/35 but 50M in run 36 ("10M / 50M", V80): before 50M was listed, run 36's day-10
# reads were rejected and the agent planned for 75M.
KNOWN_TOTALS = {200, 500, 2_000, 8_000, 10_000, 30_000, 150_000, 500_000, 2_000_000, 10_000_000, 50_000_000,
                75_000_000}
_NUMBER = re.compile(r"^(\d{1,3}(,\d{3})*|\d+(\.\d+)?[KMBT])$")  # Endless: "10.8B" (run41 day 12)
_UNITS = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000, "T": 1_000_000_000_000}


def field_mask(crop: np.ndarray, invert_filled: bool) -> np.ndarray:
    g = crop[..., 1]
    bright = g > TEXT_G
    if not invert_filled:
        return bright
    # Filled bar: dithered light green (G 139-255) with solid dark text (G <= 29); empty: dark with light text.
    # Decide "filled" from the margin rows (no text there): a column of dense dark text in the filled part is
    # mostly dark and would otherwise count as empty.
    margin = np.concatenate([g[:2], g[-2:]], axis=0)
    filled = (margin > 100).mean(axis=0) >= 0.5
    # Filled: text G <= 29, fill dither G >= 139. Empty: text G ~230, background G <= 45 (140 keeps glyphs apart).
    return np.where(filled[None, :], g < 105, g > TEXT_G)


def field_glyphs(crop: np.ndarray, name: str) -> list[Glyph]:
    m = field_mask(crop, name == "target")
    if name == "target":
        # Box borders and the bar's edge are lines that reach the margin rows; text never does.
        m = m & ~(m[:2].any(axis=0) & m[-2:].any(axis=0))[None, :]
    gs = segment(m, min_pixels=3, trim_rows=False)
    if name == "target":
        gs = [g for g in gs if g.width > 2]  # 1-2 px slivers at the bar's edge
        gs = [g for g in gs if g.x1 > 10]  # coin icon (or its fragments) at the left edge of the box
    if name == "cashback" and gs:
        gs = gs[1:]  # the coin icon comes first
    return gs


def target_mask(crop: np.ndarray) -> np.ndarray:
    m = field_mask(crop, True)
    m = m & ~(m[:2].any(axis=0) & m[-2:].any(axis=0))[None, :]
    m[:, :11] = False  # coin icon
    m[:, 99:] = False  # right border of the box (slightly slanted, so the margin rule misses parts of it)
    return m


MAX_GLYPH_W = 12  # widest target-box glyph ('0', 'K', '/'); wider blobs are touching glyphs


def _split(g: Glyph) -> list[Glyph]:
    if g.width <= MAX_GLYPH_W:
        return [g]
    ink = g.bitmap.sum(axis=0)
    lo, hi = 4, g.width - 4
    cut = lo + int(np.argmin(ink[lo:hi]))  # thinnest column away from the edges
    a = Glyph(g.x0, g.x0 + cut - 1, g.bitmap[:, :cut], g.gap_before)
    b = Glyph(g.x0 + cut + (1 if ink[cut] == 0 else 0), g.x1, g.bitmap[:, cut + (1 if ink[cut] == 0 else 0):], 0)
    return _split(a) + _split(b)


def _fill_edge(crop: np.ndarray) -> int | None:
    g = crop[..., 1]
    margin = np.concatenate([g[:2], g[-2:]], axis=0)
    filled = (margin > 100).mean(axis=0) >= 0.5
    idx = np.where(filled[11:99])[0]
    return None if idx.size == 0 else 11 + int(idx[-1])


def _split_comma(g: Glyph) -> list[Glyph]:
    """A comma glued to the digit before it ("2,"): trailing columns with ink only in the bottom rows."""
    if g.width < 9:
        return [g]
    h = g.bitmap.shape[0]
    k = 0
    for c in range(g.width - 1, -1, -1):
        rows = np.where(g.bitmap[:, c])[0]
        if rows.size and rows[0] >= h * 0.6:
            k += 1
        else:
            break
    if not 1 <= k <= 4:
        return [g]
    cut = g.width - k
    return [Glyph(g.x0, g.x0 + cut - 1, g.bitmap[:, :cut], g.gap_before),
            Glyph(g.x0 + cut, g.x1, g.bitmap[:, cut:], 0)]


def target_glyphs(crop: np.ndarray) -> list[Glyph]:
    edge = _fill_edge(crop)
    pieces: list[Glyph] = []
    for g in segment(target_mask(crop), min_pixels=3, trim_rows=False):
        rows = np.where(g.bitmap.any(axis=1))[0]
        if g.width <= 2 and rows.size and rows[-1] - rows[0] >= 9:
            continue  # tall 1-2 px sliver: the bar's edge (a comma is short)
        # a digit cut in two by the bar's edge: merge pieces that meet at the edge
        if (pieces and edge is not None and g.gap_before <= 2 and pieces[-1].x1 - 2 <= edge <= g.x0 + 2
                and g.x1 - pieces[-1].x0 + 1 <= MAX_GLYPH_W):
            a = pieces.pop()
            bmp = np.zeros((g.bitmap.shape[0], g.x1 - a.x0 + 1), bool)
            bmp[:, : a.width] |= a.bitmap
            bmp[:, g.x0 - a.x0:] |= g.bitmap
            g = Glyph(a.x0, g.x1, bmp, a.gap_before)
        pieces.append(g)
    out: list[Glyph] = []
    for g in pieces:
        for h in _split(g):
            out.extend(_split_comma(h))
    return out


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    inter = np.logical_and(a, b).sum()
    union = np.logical_or(a, b).sum()
    return float(inter / union) if union else 0.0


def sliding_read(mask: np.ndarray, lib: GlyphLibrary, min_score: float = 0.55) -> Reading:
    """Segmentation-free reading for lines whose glyphs touch or are cut by the bar's edge: from each ink start,
    place every template (±1 px) and keep the best; then continue after it."""
    cols = mask.any(axis=0)
    w_total = mask.shape[1]
    x, out, per = 0, [], []
    conf, margin = 1.0, 1.0
    while x < w_total:
        if not cols[x]:
            x += 1
            continue
        scores: dict[str, tuple[float, int]] = {}
        for ch, variants in lib.templates.items():
            for v in variants:
                w = v.shape[1]
                for dx in (-1, 0, 1):
                    x0 = x + dx
                    if x0 < 0 or x0 + w > w_total or v.shape[0] != mask.shape[0]:
                        continue
                    sc = _iou(mask[:, x0:x0 + w], v)
                    if sc > scores.get(ch, (0.0, 0))[0]:
                        scores[ch] = (sc, x0 + w)
        if not scores:
            break
        ranked = sorted(scores.items(), key=lambda kv: -kv[1][0])
        ch, (sc, end) = ranked[0]
        second = ranked[1][1][0] if len(ranked) > 1 else 0.0
        if sc < min_score:
            out.append(UNKNOWN)
            per.append((UNKNOWN, sc))
            conf = min(conf, sc)
            x += 2
            continue
        out.append(ch)
        per.append((ch, sc))
        conf, margin = min(conf, sc), min(margin, sc - second)
        x = max(end, x + 1)
    if not out:
        conf = margin = 0.0
    return Reading("".join(out), conf, margin, per)


def glyph_feature(bitmap: np.ndarray) -> np.ndarray:
    """Fixed-size grayscale thumbnail (10 x 16) of the glyph's ink box plus its width: tolerant to 1-px jitter and
    stroke-width changes of the 3D-rendered panel, still separating shapes."""
    rows = np.where(bitmap.any(axis=1))[0]
    b = bitmap[rows[0]: rows[-1] + 1] if rows.size else bitmap
    top = rows[0] if rows.size else 0
    thumb = cv2.resize(b.astype(np.float32), (10, 16), interpolation=cv2.INTER_AREA).ravel()
    # width and vertical position matter (',' is low, '1' is narrow)
    return np.concatenate([thumb, [bitmap.shape[1] / 4.0, top / 4.0, b.shape[0] / 8.0]])


class LcdClassifier:
    """Nearest neighbour over glyph features. score = 1 - d1 / scale; margin = (d2 - d1) / d2, where d1 / d2 are
    the distances to the nearest template of the best / second-best character."""

    def __init__(self, lib: GlyphLibrary):
        self.chars: list[str] = []       # characters in first-seen order
        self._feats: list[np.ndarray] = []
        self._codes: list[int] = []
        self._x: np.ndarray | None = None
        for ch, vs in lib.templates.items():
            for v in vs:
                self.add(ch, v)

    def add(self, ch: str, bitmap: np.ndarray) -> None:
        """Add one template (learning keeps the classifier in step with its library instead of rebuilding it)."""
        if ch not in self.chars:
            self.chars.append(ch)
        self._feats.append(glyph_feature(bitmap))
        self._codes.append(self.chars.index(ch))
        self._x = None

    def match(self, bitmap: np.ndarray) -> tuple[str, float, float]:
        if not self._feats:
            return UNKNOWN, 0.0, 0.0
        if self._x is None:
            self._x = np.array(self._feats, np.float32)
            self._c = np.array(self._codes)
        d = np.linalg.norm(self._x - glyph_feature(bitmap)[None, :], axis=1)
        best = np.full(len(self.chars), np.inf)
        np.minimum.at(best, self._c, d)
        order = np.argsort(best, kind="stable")
        d1 = float(best[order[0]])
        d2 = float(best[order[1]]) if len(order) > 1 else d1 + 10.0
        return self.chars[order[0]], max(0.0, 1.0 - d1 / 4.0), (d2 - d1) / max(d2, 1e-6)


def parse_amount(s: str) -> int | None:
    s = s.replace(",", "").strip()
    mult = 1
    if s and s[-1] in _UNITS:
        mult, s = _UNITS[s[-1]], s[:-1]
    try:
        return int(round(float(s) * mult))
    except ValueError:
        return None


@dataclass
class PanelReading:
    found: bool
    spins: int | None = None
    day: int | None = None
    cashback: int | None = None
    paid: int | None = None
    total: int | None = None
    readings: dict[str, Reading] | None = None

    @property
    def ok(self) -> bool:
        if not self.found or None in (self.spins, self.day, self.paid, self.total):
            return False
        return self.paid <= self.total


class TargetPanelReader:
    def __init__(self, lib: GlyphLibrary, ref: np.ndarray, target_lib: GlyphLibrary | None = None):
        self.lib, self.target_lib = lib, target_lib
        self._clf: dict[int, LcdClassifier] = {}
        self.ref = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY) if ref.ndim == 3 else ref

    @classmethod
    def from_files(cls, lib_path: Path, ref_path: Path, target_lib_path: Path | None = None) -> TargetPanelReader:
        tl = GlyphLibrary.load(target_lib_path) if target_lib_path and target_lib_path.exists() else None
        return cls(GlyphLibrary.load(lib_path), cv2.imread(str(ref_path)), tl)

    # The Market camera pose varies a little between runs: run 29 showed the panel ~3 % larger than the reference,
    # which dropped the match below the threshold (panel not found -> Health Insurance's 2 extra spins unseen) and
    # shifted the field boxes (run 28: "2M" read as 254). So the panel is located over a few scales and the region
    # is resized back to the reference scale before the fields are cut.
    SCALES = (1.0, 1.03, 0.97, 1.06, 0.94)

    def locate(self, frame: np.ndarray, min_score: float = 0.4) -> tuple[int, int, float] | None:
        y0, y1, x0, x1 = SEARCH
        g = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        # The reference scale first (the glyph library was learned there; resizing blurs the thin LCD glyphs and
        # cost the LCD gate 74 reads); other scales only when the panel is not found at 1.0.
        best = None
        for s in self.SCALES:
            ref = self.ref if s == 1.0 else cv2.resize(self.ref, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            if ref.shape[0] > g.shape[0] or ref.shape[1] > g.shape[1]:
                continue
            _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(g, ref, cv2.TM_CCOEFF_NORMED))
            if s == 1.0 and score >= min_score:
                return x0 + loc[0], y0 + loc[1], 1.0
            if best is None or score > best[0]:
                best = (score, x0 + loc[0], y0 + loc[1], s)
        if best is None or best[0] < min_score:
            return None
        return best[1], best[2], best[3]

    def crops(self, frame: np.ndarray) -> dict[str, np.ndarray] | None:
        at = self.locate(frame)
        if at is None:
            return None
        x, y, s = at
        if s != 1.0:
            h = max(b for _, b, _, _ in FIELDS.values())
            w = max(d for _, _, _, d in FIELDS.values())
            region = frame[y: y + int(round(h * s)) + 2, x: x + int(round(w * s)) + 2]
            frame = cv2.resize(region, None, fx=1.0 / s, fy=1.0 / s, interpolation=cv2.INTER_LINEAR)
            x = y = 0
        return {n: frame[y + a: y + b, x + c: x + d] for n, (a, b, c, d) in FIELDS.items()}

    def _chars(self, gs: list[Glyph], lib: GlyphLibrary) -> list[tuple[str, float, float, int]]:
        clf = self._clf.get(id(lib))
        if clf is None:
            clf = self._clf[id(lib)] = LcdClassifier(lib)
        return [(*clf.match(g.bitmap), g.gap_before) for g in gs]

    @staticmethod
    def _sure(c: tuple[str, float, float, int]) -> bool:
        return c[1] >= LCD_MIN_SCORE and c[2] >= LCD_MIN_MARGIN

    def read(self, frame: np.ndarray) -> PanelReading:
        cs = self.crops(frame)
        if cs is None:
            return PanelReading(False)
        top = {n: self._chars(field_glyphs(cs[n], n), self.lib) for n in ("spins", "day", "cashback")}
        tgt = self._chars(target_glyphs(cs["target"]), self.target_lib or self.lib)
        readings = {n: _as_reading(v) for n, v in {**top, "target": tgt}.items()}
        out = PanelReading(True, readings=readings)
        sp = top["spins"]
        if sp and sp[0][0].isdigit() and self._sure(sp[0]):
            out.spins = int(sp[0][0])
        dy = top["day"]  # "DAY n": the number is everything after the widest gap ("DA" may touch)
        if len(dy) >= 2:
            cut = max(range(1, len(dy)), key=lambda i: dy[i][3])
            num = dy[cut:]
            if num and all(c[0].isdigit() and self._sure(c) for c in num):
                out.day = int("".join(c[0] for c in num))
        cb = top["cashback"]
        if cb and all(self._sure(c) and (c[0].isdigit() or c[0] == ",") for c in cb):
            out.cashback = parse_amount("".join(c[0] for c in cb))
        if tgt and all(c[2] >= TARGET_MIN_MARGIN for c in tgt):
            text = "".join(c[0] for c in tgt)
            if text.count("/") == 1:
                a, b = text.split("/")
                if _NUMBER.match(a) and _NUMBER.match(b):
                    paid, total = parse_amount(a), parse_amount(b)
                    # Endless (day 11+) targets are not on the table ("50M / 300M", V81): a new total is accepted
                    # there when it is large and the day itself was read.
                    endless = out.day is not None and out.day > 10 and total is not None and total >= 100_000_000
                    if (total in KNOWN_TOTALS or endless) and paid is not None and 0 <= paid <= total:
                        out.paid, out.total = paid, total
        return out


def _as_reading(chars: list[tuple[str, float, float, int]]) -> Reading:
    if not chars:
        return Reading("", 0.0, 0.0, [])
    return Reading("".join(c[0] for c in chars), min(c[1] for c in chars), min(c[2] for c in chars),
                   [(c[0], c[1]) for c in chars])
