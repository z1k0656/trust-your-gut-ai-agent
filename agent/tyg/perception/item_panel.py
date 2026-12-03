"""Item panel reader: the large black panel at the bottom centre that names a hovered item (Market balls and
Mementos, slots), e.g. "SPIKY BALL ... COMMON" (FACTS V24, V40; seen in the market01/machine01 sweeps).

The panel grows upward with the description, so its top edge is found first (a run of fully dark rows), and the
title is the first text line below it. Titles are upper-case, white or in the rarity colour. The rarity word is
right-aligned on the same line and cut off by a wide gap.

Unseen letters are common (each item name is new), so besides the full reading the reader can confirm a known
last word: `suffix="BALL"` accepts "<anything> BALL" when the last four glyphs are confidently B, A, L, L.

Known names (2026-12-02): every unlocked item's name is in knowledge/items.json (COLLECTION screen), so a title is
matched against that closed list instead of being read letter by letter: same word lengths, same rarity (title
colour), no confidently read letter that disagrees, and a clear winner. A match then teaches the reader the
letters it did not know yet (saved to the glyph library), so reading improves as the agent shops.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tyg.perception.glyphs import UNKNOWN, Glyph, GlyphLibrary, Reading, read_glyphs, segment  # noqa: F401

X0, X1 = 570, 1350        # panel columns used to find its top edge
TITLE_X = (572, 1180)     # title search columns (rarity word sits further right)
SPACE_GAP = 9
END_GAP = 40              # a gap this wide ends the title
# Suffix check (purchase verification only, never a bet): Market lighting lowers glyph scores a little (a live
# "GOLDEN PIGGY BALL" was read right but rejected at the 0.97 floor, 2026-12-01).
SUFFIX_MIN_SCORE, SUFFIX_MIN_MARGIN = 0.90, 0.10


def panel_top(frame: np.ndarray, y_from: int = 600, y_to: int = 1060) -> int | None:
    dark = (frame[y_from:y_to, X0:X1].max(axis=2) < 30).mean(axis=1) >= 0.98
    for i in range(1, len(dark) - 10):
        if dark[i: i + 10].all() and not dark[i - 1]:
            return y_from + i
    return None


def title_glyphs(frame: np.ndarray) -> list[Glyph]:
    top = panel_top(frame)
    if top is None:
        return []
    band = frame[top + 10: top + 56, TITLE_X[0]: TITLE_X[1]]
    gs = segment(band.max(axis=2) > 170, trim_rows=True)
    out: list[Glyph] = []
    for g in gs:
        if out and g.gap_before >= END_GAP:
            break
        out.append(g)
    return out


@dataclass
class PanelTitle:
    present: bool
    reading: Reading
    suffix_ok: bool = False

    @property
    def text(self) -> str:
        return self.reading.text

    @property
    def ok(self) -> bool:
        return self.present and (self.reading.ok or self.suffix_ok)


SURE_SCORE, SURE_MARGIN = 0.90, 0.10   # a letter that may veto a candidate name
MIN_LEAD = 2                           # the winner's evidence must beat the runner-up by this many letters
LEARN_MIN_EVIDENCE = 3                 # agreeing sure letters needed before a match teaches new letters


def title_rarity(frame: np.ndarray, gs: list[Glyph]) -> str | None:
    """Rarity from the title colour: white Common, blue Rare, purple Epic, yellow Legendary (COLLECTION, V74)."""
    top = panel_top(frame)
    if top is None or not gs:
        return None
    band = frame[top + 10: top + 56, TITLE_X[0]: TITLE_X[1]].astype(np.int16)
    x0, x1 = gs[0].x0, gs[-1].x1 + 1
    px = band[:, x0:x1].reshape(-1, 3)
    px = px[px.max(axis=1) > 170]
    if len(px) < 20:
        return None
    b, g, r = px.mean(axis=0)
    if min(b, g, r) > 170:
        return "Common"
    if b > 170 and r < 140:
        return "Rare"
    if r > 150 and b > 150 and g < 120:
        return "Epic"
    if r > 170 and g > 150 and b < 120:
        return "Legendary"
    return None


def _letters(word: str) -> str:
    """Upper-case letters and digits only (accents removed): punctuation is not a reliable glyph."""
    w = unicodedata.normalize("NFKD", word)
    return "".join(c for c in w.upper() if c.isalnum())


def match_name(words: list[list[str | None]], rarity: str | None, vocab: dict[str, str | None]
               ) -> tuple[str | None, int]:
    """Best known name for a title given per-word sure letters (None = not sure) and its rarity.

    Candidates need the same number of words and letters per word (punctuation ignored) and the same rarity when
    both are known; a sure letter that disagrees rules the candidate out. Evidence = number of agreeing sure
    letters. Returns (name, evidence) for a clear winner, else (None, best evidence)."""
    scored: list[tuple[int, str]] = []
    for name, rar in vocab.items():
        ws = [_letters(w) for w in name.split()]
        ws = [w for w in ws if w]
        if len(ws) != len(words) or any(len(a) != len(b) for a, b in zip(ws, words, strict=True)):
            continue
        if rarity and rar and rarity != rar:
            continue
        ev, bad = 0, False
        for wn, wg in zip(ws, words, strict=True):
            for c, g in zip(wn, wg, strict=True):
                if g is None:
                    continue
                if g != c:
                    bad = True
                    break
                ev += 1
            if bad:
                break
        if not bad:
            scored.append((ev, name))
    if not scored:
        return None, 0
    scored.sort(reverse=True)
    best = scored[0]
    second = scored[1][0] if len(scored) > 1 else -MIN_LEAD
    if len(scored) == 1 or best[0] - second >= MIN_LEAD:
        return best[1], best[0]
    return None, best[0]


class ItemPanelReader:
    def __init__(self, lib: GlyphLibrary, suffix: str | None = None, vocab: dict[str, str | None] | None = None,
                 lib_path: Path | None = None):
        self.lib, self.suffix, self.vocab, self.lib_path = lib, suffix, vocab or {}, lib_path

    @classmethod
    def from_file(cls, path: Path, suffix: str | None = None, vocab: dict[str, str | None] | None = None
                  ) -> ItemPanelReader:
        return cls(GlyphLibrary.load(path), suffix, vocab, path)

    def words(self, gs: list[Glyph]) -> list[list[tuple[Glyph, str | None]]]:
        out: list[list[tuple[Glyph, str | None]]] = []
        for g in gs:
            if not out or g.gap_before >= SPACE_GAP:
                out.append([])
            ch, score, margin = self.lib.match(g.bitmap)
            sure = ch != UNKNOWN and score >= SURE_SCORE and (margin >= SURE_MARGIN or score >= 0.999)
            out[-1].append((g, ch if sure else None))
        return out

    def read(self, frame: np.ndarray) -> PanelTitle:
        gs = title_glyphs(frame)
        r = read_glyphs(gs, self.lib, space_gap=SPACE_GAP)
        if gs and self.vocab:
            ws = self.words(gs)
            name, ev = match_name([[c for _, c in w] for w in ws], title_rarity(frame, gs), self.vocab)
            if name is not None:
                if ev >= LEARN_MIN_EVIDENCE:  # a match on word lengths alone may name it, but must not teach
                    self._learn(ws, name)
                return PanelTitle(True, Reading(name, 1.0, 1.0, [(c, 1.0) for c in name]), True)
        return PanelTitle(bool(gs), r, self._suffix_ok(gs))

    def _learn(self, ws: list[list[tuple[Glyph, str | None]]], name: str) -> None:
        """Teach the letters of a matched name that were not read for sure (self-labelling)."""
        new = False
        for (wg, wn) in zip(ws, [_letters(w) for w in name.split() if _letters(w)], strict=True):
            for (g, sure), c in zip(wg, wn, strict=True):
                if sure is None:
                    n = len(self.lib.templates.get(c, []))
                    self.lib.add(c, g.bitmap)
                    new |= len(self.lib.templates.get(c, [])) > n
        if new and self.lib_path is not None:
            self.lib.save(self.lib_path)

    def _suffix_ok(self, gs: list[Glyph]) -> bool:
        if not self.suffix or len(gs) <= len(self.suffix):
            return False
        tail = gs[-len(self.suffix):]
        if tail[0].gap_before < SPACE_GAP:  # the suffix must be its own word
            return False
        for g, want in zip(tail, self.suffix, strict=True):
            ch, score, margin = self.lib.match(g.bitmap)
            if ch != want or ch == UNKNOWN or score < SUFFIX_MIN_SCORE:
                return False
            if margin < SUFFIX_MIN_MARGIN and score < 0.999:
                return False
        return True
