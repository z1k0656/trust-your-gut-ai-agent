"""HUD reader: cash and tokens from the top-right overlay (FACTS V9; PLAN.md v4 §5.3).

Layout at 1920x1080: two right-anchored black boxes (cash, then tokens). Cash digits are white, token digits
yellow; each number has an icon on its left (green cash sign, gold coin). Boxes grow leftwards with the number
of digits, so the reader scans a wide band and keeps only glyphs that sit on pure black just above and below
(i.e. inside a HUD box), which rejects bright scene pixels and overlays.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tyg.perception.glyphs import Glyph, GlyphLibrary, Reading, read_glyphs, segment

BAND_Y = (48, 94)          # rows that contain the digits (incl. comma descender)
SCAN_X = (1300, 1920)      # columns scanned (cash box grows leftwards)
ABOVE_Y = (41, 46)         # rows inside the box above the digits (must be black)
BELOW_Y = (95, 100)        # rows inside the box below the digits (must be black)
BLACK_MAX = 70            # boxes are translucent black: ~35 over bright scenery (p1_r_t2), digits are > 200
COIN_MIN_WIDTH = 24        # the gold coin icon is wider than any digit
NUMBER_RE = re.compile(r"^\d{1,3}(,\d{3})*$")


def white_mask(rgb: np.ndarray) -> np.ndarray:
    return rgb.min(axis=2) > 200


def yellow_mask(bgr: np.ndarray) -> np.ndarray:
    b, g, r = bgr[..., 0].astype(int), bgr[..., 1].astype(int), bgr[..., 2].astype(int)
    return (r > 200) & (g > 140) & (b < 100)


def _inside_box(frame: np.ndarray, x0: int, x1: int) -> bool:
    above = frame[ABOVE_Y[0]: ABOVE_Y[1] + 1, x0: x1 + 1]
    below = frame[BELOW_Y[0]: BELOW_Y[1] + 1, x0: x1 + 1]
    return bool(above.max() <= BLACK_MAX and below.max() <= BLACK_MAX)


def _boxed_glyphs(frame: np.ndarray, mask: np.ndarray) -> list[Glyph]:
    band = mask[BAND_Y[0]: BAND_Y[1] + 1, SCAN_X[0]: SCAN_X[1]]
    out = []
    for g in segment(band, trim_rows=False):
        ax0, ax1 = g.x0 + SCAN_X[0], g.x1 + SCAN_X[0]
        if _inside_box(frame, ax0, ax1):
            out.append(Glyph(ax0, ax1, g.bitmap, g.gap_before))
    return out


def _cluster_rightmost(glyphs: list[Glyph], max_gap: int = 12) -> list[Glyph]:
    """Keep the rightmost run of glyphs whose gaps are small (one number); drops stray far-left blobs."""
    if not glyphs:
        return []
    keep = [glyphs[-1]]
    for g in reversed(glyphs[:-1]):
        if keep[0].x0 - g.x1 - 1 > max_gap:
            break
        keep.insert(0, g)
    return keep


def hud_glyphs(frame: np.ndarray) -> tuple[list[Glyph], list[Glyph]]:
    """(cash glyphs, token glyphs) from a full 1920x1080 BGR frame."""
    # Work on the HUD strip only (masks over the full frame cost ~70 ms); keep full-frame coordinates.
    strip = np.zeros_like(frame[: BELOW_Y[1] + 1])
    strip[ABOVE_Y[0]:, SCAN_X[0]: SCAN_X[1]] = frame[ABOVE_Y[0]: BELOW_Y[1] + 1, SCAN_X[0]: SCAN_X[1]]
    frame = strip
    cash = _cluster_rightmost(_boxed_glyphs(frame, white_mask(frame)))
    tok = _boxed_glyphs(frame, yellow_mask(frame))
    tok = [g for g in tok if g.width < COIN_MIN_WIDTH or g.bitmap.sum() < 40]
    tok = [g for g in tok if not cash or g.x0 > cash[-1].x1]  # tokens box is right of the cash box
    return cash, _cluster_rightmost(tok)


def parse_number(text: str) -> int | None:
    return int(text.replace(",", "")) if NUMBER_RE.match(text) else None


@dataclass
class HudState:
    cash: int | None
    tokens: int | None
    cash_reading: Reading
    tokens_reading: Reading

    @property
    def ok(self) -> bool:
        return (self.cash is not None and self.tokens is not None
                and self.cash_reading.ok and self.tokens_reading.ok)


class HudReader:
    def __init__(self, lib: GlyphLibrary):
        self.lib = lib

    @classmethod
    def from_file(cls, path: Path) -> HudReader:
        return cls(GlyphLibrary.load(path))

    def read(self, frame: np.ndarray) -> HudState:
        cash_g, tok_g = hud_glyphs(frame)
        rc = _comma_tolerant(read_glyphs(cash_g, self.lib))
        rt = _comma_tolerant(read_glyphs(tok_g, self.lib))
        return HudState(parse_number(rc.text), parse_number(rt.text), rc, rt)


COMMA_MIN = 0.85  # commas render with sub-pixel variants (0.96 seen live); their position is checked by NUMBER_RE


def _comma_tolerant(r: Reading) -> Reading:
    """Digits keep the full confidence floor; a comma only needs COMMA_MIN, because a misplaced or invented comma
    fails the digit-grouping check in parse_number anyway."""
    if not r.glyphs or not any(c == "," for c, _ in r.glyphs):
        return r
    digits = [sc for c, sc in r.glyphs if c != ","]
    commas = [sc for c, sc in r.glyphs if c == ","]
    if commas and min(commas) >= COMMA_MIN and digits:
        return Reading(r.text, min(digits), r.margin, r.glyphs)
    return r
