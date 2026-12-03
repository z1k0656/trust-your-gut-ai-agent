"""Item icon catalogue: hover an item once, then know it by its picture (user's design, 2026-12-02).

Reading a Market item's name needs a hover (aim the crosshair, wait for the title to grow in and agree twice, ~1-3 s
per item). The picture of the item does not change, so the first confident title read stores a crop of the item
under the crosshair as a template for that name. Later the agent recognises an item from any frame by template
matching, without hovering, and looks its effect up in knowledge/items.json. Hovering is then only needed to click
(every click stays hover-verified) and for items never seen before.

Acceptance is strict (a wrong item means a wrong purchase): best score >= 0.80 and >= 0.10 ahead of the next name;
anything else is "unknown" and must be hovered. Templates: assets/items/icons.npz (git-ignored, grows during play).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
ICONS = ROOT / "assets" / "items" / "icons.npz"
KNOWLEDGE = ROOT / "knowledge" / "items.json"

CROSSHAIR = (960, 540)
HALF = (70, 70)  # half width / height of the crop around the crosshair (full-res); the hovered item sits there


def crosshair_crop(frame: np.ndarray, half: tuple[int, int] = HALF) -> np.ndarray:
    x, y = CROSSHAIR
    return frame[y - half[1]: y + half[1], x - half[0]: x + half[0]].copy()


@dataclass
class IconRead:
    name: str | None
    score: float
    lead: float
    best_guess: str | None = None


class IconCatalog:
    MIN_SCORE, MIN_LEAD = 0.80, 0.10
    SAME = 0.97          # a new crop this close to a stored one of the same name adds nothing
    MAX_VARIANTS = 6     # lighting / pose variants kept per name

    def __init__(self, items: dict[str, list[np.ndarray]] | None = None):
        self.items: dict[str, list[np.ndarray]] = items or {}

    @classmethod
    def load(cls, path: Path = ICONS) -> IconCatalog:
        if not path.exists():
            return cls()
        items: dict[str, list[np.ndarray]] = {}
        with np.load(path) as d:
            for key in sorted(d.files):
                items.setdefault(key.rsplit("__", 1)[0].replace("_", " "), []).append(d[key])
        return cls(items)

    def save(self, path: Path = ICONS) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        arrays = {f"{n.replace(' ', '_')}__{i:02d}": img for n, vs in self.items.items() for i, img in enumerate(vs)}
        np.savez_compressed(path, **arrays)

    @staticmethod
    def _score(region: np.ndarray, tmpl: np.ndarray) -> float:
        if tmpl.shape[0] > region.shape[0] or tmpl.shape[1] > region.shape[1]:
            return -1.0
        return float(cv2.matchTemplate(region, tmpl, cv2.TM_CCOEFF_NORMED).max())

    def prune(self, valid: set[str]) -> int:
        """Drop pictures stored under names that are not known item names (misreads). Returns how many names."""
        bad = [n for n in self.items if n not in valid]
        for n in bad:
            del self.items[n]
        return len(bad)

    def learn(self, name: str, crop: np.ndarray) -> bool:
        """Store `crop` as a template for `name` (after a confident title read). True if it was new."""
        vs = self.items.setdefault(name, [])
        if len(vs) >= self.MAX_VARIANTS or any(self._score(crop, v) >= self.SAME for v in vs if v.shape == crop.shape):
            return False
        vs.append(crop.copy())
        return True

    def recognize(self, region: np.ndarray) -> IconRead:
        """Best name for the item in `region` (a crop at least as large as the templates)."""
        best: dict[str, float] = {}
        for name, vs in self.items.items():
            best[name] = max(self._score(region, v) for v in vs)
        if not best:
            return IconRead(None, 0.0, 0.0)
        ranked = sorted(best.items(), key=lambda kv: -kv[1])
        top, score = ranked[0]
        lead = score - (ranked[1][1] if len(ranked) > 1 else 0.0)
        ok = score >= self.MIN_SCORE and lead >= self.MIN_LEAD
        return IconRead(top if ok else None, score, lead, top)


def load_knowledge(path: Path = KNOWLEDGE) -> dict[str, dict]:
    """name (upper case, as the game titles it) -> {kind, effect, rarity, source, status}."""
    d = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for kind in ("mementos", "balls", "consumables"):
        for name, entry in d.get(kind, {}).items():
            out[name] = {"kind": kind[:-1], **entry}
    return out
