"""Crosshair tooltip reader (FACTS V15, V17; PLAN.md v4 §5.2 hover-verify, §5.3).

In look mode the small tooltip appears at a fixed place right-below the crosshair: an opaque black box whose
first line is the title (e.g. "31 Straight", "28 - 33 Six Line", "Column"). Bet numbers are white digits on
grey/red squares; text is white. The title is read with the glyph engine over a FIXED row band (letters with
descenders like 'g' would otherwise change the line height).

Coordinates are full-frame (1920x1080). `TITLE_BAND` is measured from hover sweeps (data/sweeps/).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tyg.perception.glyphs import Glyph, GlyphLibrary, Reading, read_glyphs, segment

BOX_TOP_Y = 585            # first black row of the tooltip box
TITLE_BAND_Y = (594, 626)  # rows of the title line (tuned on sweep data)
TITLE_X = (1012, 1420)     # columns scanned for the title
ICON_GAP = 28              # a gap this wide ends the title (bet-type icon sits at the far right)
SPACE_GAP = 9              # gap that means a space between words


def white_mask(bgr: np.ndarray) -> np.ndarray:
    return bgr.min(axis=2) > 200


def yellow_text_mask(bgr: np.ndarray) -> np.ndarray:
    """Number tiles can be yellow digits on red (a pocket that changed colour, run17 day 7: "31" on red)."""
    b, g, r = bgr[..., 0].astype(int), bgr[..., 1].astype(int), bgr[..., 2].astype(int)
    return (r > 200) & (g > 170) & (b < 120)


def bright_mask(bgr: np.ndarray) -> np.ndarray:
    """Item titles are drawn in their rarity colour (e.g. blue for Rare); used when no white title is found."""
    return bgr.max(axis=2) > 170


def box_top(frame: np.ndarray, width: int = 200) -> int | None:
    """First row of the opaque black title box (observed 584 or 585; may slide during the fade-in).

    A true edge has dark rows below and a non-dark row above. When the scenery above the box is dark as well
    (seen at the PAY button: a pipe shadow made row 577 look like the edge), the edge is not visible and the
    nominal row is used. `width`: columns checked from the box's left edge; a consumable's box ("Saw / USE /
    DISCARD", V83) is only ~130 px wide, so its reader uses a narrower strip.
    """
    y0 = BOX_TOP_Y - 8
    strip = frame[y0 - 1: BOX_TOP_Y + 14, TITLE_X[0]: TITLE_X[0] + width].max(axis=2)
    dark = (strip < 30).mean(axis=1) > 0.9
    starts = [i for i in range(1, 18) if dark[i: i + 6].all()]
    if not starts:
        return None
    edges = [i for i in starts if not dark[i - 1]]
    if edges:
        return y0 - 1 + min(edges, key=lambda i: abs(y0 - 1 + i - BOX_TOP_Y))
    return BOX_TOP_Y


def tooltip_present(frame: np.ndarray, width: int = 200) -> bool:
    return box_top(frame, width) is not None


def small_tooltip_present(frame: np.ndarray) -> bool:
    """A narrow item tooltip (consumables): dark box edge over 90 px AND white title pixels in it. A dark floor
    passes the box test alone (vent probe 2026-12-03: 47 false hits), never the white title."""
    top = box_top(frame, width=90)
    if top is None:
        return False
    dy = top - BOX_TOP_Y
    band = frame[TITLE_BAND_Y[0] + dy: TITLE_BAND_Y[1] + dy + 1, TITLE_X[0]: TITLE_X[0] + 90]
    return int(white_mask(band).sum()) >= 40


def title_glyphs(frame: np.ndarray, width: int = 200) -> list[Glyph]:
    top = box_top(frame, width)
    if top is None:
        return []
    dy = top - BOX_TOP_Y
    region = frame[TITLE_BAND_Y[0] + dy: TITLE_BAND_Y[1] + dy + 1, TITLE_X[0]: TITLE_X[1]]
    white = white_mask(region)
    if segment(white, trim_rows=False):
        # bet titles: white words, plus a number tile that can be yellow on red ("31" after a colour change)
        gs = segment(white | yellow_text_mask(region), trim_rows=False)
    else:
        # item titles in their rarity colour (no white text): unchanged fallback
        gs = segment(bright_mask(region), trim_rows=False)
    out: list[Glyph] = []
    for g in gs:
        if out and g.gap_before >= ICON_GAP:
            break
        out.append(Glyph(g.x0 + TITLE_X[0], g.x1 + TITLE_X[0], g.bitmap, g.gap_before))
    return out


SETTLED_MIN_HEIGHT = 21   # tallest title glyph at full scale; the grow-in animation draws it smaller (14-19)


def title_settled(glyphs: list[Glyph], min_height: int = SETTLED_MIN_HEIGHT) -> bool:
    """False while the tooltip's grow-in animation is still running (text drawn below full size)."""
    if not glyphs:
        return False
    tallest = max(int(np.ptp(np.where(g.bitmap.any(axis=1))[0])) + 1 for g in glyphs)
    return tallest >= min_height


def title_key(frame: np.ndarray) -> bytes:
    """Exact identity of the title bitmap (for grouping identical tooltips)."""
    gs = title_glyphs(frame)
    if not gs:
        return b""
    return b"|".join(np.packbits(g.bitmap).tobytes() + bytes([g.bitmap.shape[1], min(g.gap_before, 255)]) for g in gs)


@dataclass
class TooltipTitle:
    present: bool
    reading: Reading
    settled: bool = True

    @property
    def text(self) -> str:
        return self.reading.text

    @property
    def ok(self) -> bool:
        return self.present and self.settled and self.reading.ok


class TooltipReader:
    def __init__(self, lib: GlyphLibrary, box_width: int = 200, min_height: int = SETTLED_MIN_HEIGHT):
        self.lib, self.box_width, self.min_height = lib, box_width, min_height

    @classmethod
    def from_file(cls, path: Path, box_width: int = 200, min_height: int = SETTLED_MIN_HEIGHT) -> TooltipReader:
        return cls(GlyphLibrary.load(path), box_width, min_height)

    def read(self, frame: np.ndarray) -> TooltipTitle:
        present = tooltip_present(frame, self.box_width)
        gs = title_glyphs(frame, self.box_width) if present else []
        r = read_glyphs(gs, self.lib, space_gap=SPACE_GAP)
        return TooltipTitle(present, r, title_settled(gs, self.min_height))
