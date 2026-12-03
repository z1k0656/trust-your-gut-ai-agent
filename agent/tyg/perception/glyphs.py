"""Glyph OCR for the game's fixed-size pixel fonts (PLAN.md v4 §5.3).

The game renders HUD/LCD/tooltip text in pixel fonts at a fixed scale (1920x1080, no UI scaling), so a character
always produces the same bitmap. Reading is: colour mask -> split the line into glyphs at empty columns -> match
each glyph bitmap against a template library -> join, inserting spaces at wide gaps.

Every glyph is cut over the *line's* full height, so characters that differ only in vertical position (',' vs
"'") stay distinct. The library is learned from labeled crops (`GlyphLibrary.learn`) and saved as .npz under
assets/glyphs/ (git-ignored: it is derived from game art).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

# Marker for a glyph that matches no template. Not "?": the game uses real question marks ("Ring for Reroll?").
UNKNOWN = "\ufffd"


@dataclass
class Glyph:
    x0: int          # first column (in the mask's coordinates)
    x1: int          # last column, inclusive
    bitmap: np.ndarray  # bool, shape (line_height, width)
    gap_before: int  # empty columns since the previous glyph (0 for the first)

    @property
    def width(self) -> int:
        return self.bitmap.shape[1]


def segment(mask: np.ndarray, min_pixels: int = 2, trim_rows: bool = True) -> list[Glyph]:
    """Split a boolean line mask into glyphs at empty columns.

    trim_rows=True cuts the line to its ink rows (for text at unknown heights). Use False when the mask is
    already a fixed band at a known screen position (HUD), so every glyph keeps the same height and offset.
    """
    mask = np.asarray(mask, dtype=bool)
    rows = np.where(mask.any(axis=1))[0]
    if rows.size == 0:
        return []
    line = mask[rows[0]: rows[-1] + 1] if trim_rows else mask
    cols = line.any(axis=0)
    glyphs: list[Glyph] = []
    x = 0
    w = line.shape[1]
    last_end = None
    while x < w:
        if not cols[x]:
            x += 1
            continue
        start = x
        while x < w and cols[x]:
            x += 1
        bmp = line[:, start:x]
        if bmp.sum() >= min_pixels:
            gap = 0 if last_end is None else start - last_end - 1
            glyphs.append(Glyph(start, x - 1, bmp.copy(), gap))
            last_end = x - 1
    return glyphs


def _score(a: np.ndarray, b: np.ndarray) -> float:
    """Similarity of two same-height bitmaps: IoU after padding the narrower one (best horizontal offset)."""
    if a.shape[0] != b.shape[0]:
        return 0.0
    if a.shape[1] < b.shape[1]:
        a, b = b, a
    dw = a.shape[1] - b.shape[1]
    if dw > 2:
        return 0.0
    best = 0.0
    for off in range(dw + 1):
        bb = np.zeros_like(a)
        bb[:, off: off + b.shape[1]] = b
        inter = np.logical_and(a, bb).sum()
        union = np.logical_or(a, bb).sum()
        if union:
            best = max(best, inter / union)
    return float(best)


@dataclass
class GlyphLibrary:
    templates: dict[str, list[np.ndarray]] = field(default_factory=dict)
    max_variants: int = 4

    def add(self, ch: str, bitmap: np.ndarray) -> None:
        variants = self.templates.setdefault(ch, [])
        if any(v.shape == bitmap.shape and np.array_equal(v, bitmap) for v in variants):
            return
        if len(variants) < self.max_variants:
            variants.append(bitmap.astype(bool))

    def match(self, bitmap: np.ndarray) -> tuple[str, float, float]:
        """Best character, its score, and the margin to the best *different* character."""
        scores: dict[str, float] = {}
        for ch, variants in self.templates.items():
            scores[ch] = max(_score(bitmap, v) for v in variants)
        if not scores:
            return UNKNOWN, 0.0, 0.0
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        best_ch, best = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        return best_ch, best, best - second

    def learn(self, glyphs: list[Glyph], label: str) -> bool:
        """Add glyphs under the characters of `label` (spaces ignored). Returns False if the counts don't match."""
        chars = [c for c in label if not c.isspace()]
        if len(chars) != len(glyphs):
            return False
        for g, c in zip(glyphs, chars, strict=True):
            self.add(c, g.bitmap)
        return True

    # --- persistence ----------------------------------------------------------------------------------------
    def save(self, path: Path) -> None:
        arrays = {}
        for ch, variants in self.templates.items():
            for i, v in enumerate(variants):
                arrays[f"{ord(ch)}_{i}"] = v
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, **arrays)

    @classmethod
    def load(cls, path: Path) -> GlyphLibrary:
        lib = cls()
        with np.load(path) as data:
            for key in sorted(data.files):
                code, _ = key.split("_")
                lib.templates.setdefault(chr(int(code)), []).append(data[key].astype(bool))
        return lib


@dataclass
class Reading:
    text: str
    confidence: float          # min per-glyph score (0..1)
    margin: float              # min per-glyph margin to the runner-up character
    glyphs: list[tuple[str, float]]

    # Thresholds from tooltip PBS cross-validation: wrong reads from unseen characters peaked at 0.897 (11-30)
    # and 0.962 ('Odd' -> 'Ddd' with 'O' unseen, 12-01); correct reads score 0.98-1.0. Exact matches (1.0) are
    # accepted even when a similar letter is close ('O'/'D', 'l'/'I' give margins < 0.05).
    MIN_CONFIDENCE = 0.97
    MIN_MARGIN = 0.05

    @property
    def ok(self) -> bool:
        if UNKNOWN in self.text or self.confidence < self.MIN_CONFIDENCE:
            return False
        return self.margin >= self.MIN_MARGIN or self.confidence >= 0.999


def read_glyphs(glyphs: list[Glyph], lib: GlyphLibrary, space_gap: int | None = None, min_score: float = 0.6) -> Reading:
    out: list[str] = []
    per: list[tuple[str, float]] = []
    conf, margin = 1.0, 1.0
    for g in glyphs:
        if space_gap is not None and out and g.gap_before >= space_gap:
            out.append(" ")
        ch, score, m = lib.match(g.bitmap)
        if score < min_score:
            ch = UNKNOWN
        out.append(ch)
        per.append((ch, score))
        conf, margin = min(conf, score), min(margin, m)
    if not glyphs:
        conf = margin = 0.0
    return Reading("".join(out), conf, margin, per)
