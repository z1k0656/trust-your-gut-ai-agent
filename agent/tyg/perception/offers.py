"""Offer screen reader (FACTS V25, V41): which three offers are on the cards, recognised by their icons.

The offer screen is a fixed camera view with a free cursor: three cards (left, middle, right), each with a coloured
pixel-art icon, a title in capitals and a description. Titles are ~7 px tall at half resolution and slanted on the
side cards, so text matching was unreliable (leave-one-screen-out gave confident wrong reads); the icons are larger
and distinctive: every offer seen on two screens was recognised at a different card position (scores 0.65-0.77,
>= 0.11 ahead of the runner-up) while offers never seen scored <= 0.65. Acceptance therefore needs >= 0.68 and a
0.12 lead; anything else is "unknown" and is never picked. Icon templates: assets/offers/icons.npz (git-ignored).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

CARD_X = (275, 480, 690)          # half-res card centres
ICON_Y = (225, 193, 225)          # half-res icon centres (the middle card sits higher)
ICON_HALF = (32, 22)              # half width, half height of the icon crop (half-res)
SEARCH_PAD = 10
CARD_CLICK = ((550, 560), (960, 520), (1380, 560))   # full-res click points (run 01)
LATER_CLICK = (1140, 940)                            # "I'll Answer Later" (full-res)


def to_half(frame: np.ndarray) -> np.ndarray:
    return frame if frame.shape[1] == 960 else cv2.resize(frame, (960, 540), interpolation=cv2.INTER_AREA)


def icon_crop(half: np.ndarray, pos: int, pad: int = 0) -> np.ndarray:
    cx, cy = CARD_X[pos], ICON_Y[pos]
    hw, hh = ICON_HALF
    return half[cy - hh - pad: cy + hh + pad, cx - hw - pad: cx + hw + pad]


@dataclass
class CardRead:
    title: str | None
    score: float
    margin: float
    best_guess: str | None = None


class OfferReader:
    MIN_SCORE, MIN_LEAD = 0.68, 0.12

    def __init__(self, templates: list[tuple[str, np.ndarray]]):
        self.templates = templates

    @classmethod
    def load(cls, path: Path) -> OfferReader:
        items = []
        with np.load(path) as d:
            for key in sorted(d.files):
                items.append((key.rsplit("__", 1)[0].replace("_", " "), d[key]))
        return cls(items)

    def read_card(self, half: np.ndarray, pos: int) -> CardRead:
        region = icon_crop(half, pos, SEARCH_PAD)
        best: dict[str, float] = {}
        for title, tmpl in self.templates:
            if tmpl.shape[0] > region.shape[0] or tmpl.shape[1] > region.shape[1]:
                continue
            s = float(cv2.matchTemplate(region, tmpl, cv2.TM_CCOEFF_NORMED).max())
            best[title] = max(best.get(title, -1.0), s)
        if not best:
            return CardRead(None, 0.0, 0.0)
        ranked = sorted(best.items(), key=lambda kv: -kv[1])
        top, score = ranked[0]
        lead = score - (ranked[1][1] if len(ranked) > 1 else 0.0)
        ok = score >= self.MIN_SCORE and lead >= self.MIN_LEAD
        return CardRead(top if ok else None, score, lead, top)

    def read(self, frame: np.ndarray) -> list[CardRead]:
        half = to_half(frame)
        return [self.read_card(half, p) for p in range(3)]


def cards_ready(frame: np.ndarray) -> bool:
    """All three cards show an icon (the cards fly in one by one; a blank card once matched an icon at 0.78)."""
    half = to_half(frame)
    for p in range(3):
        crop = icon_crop(half, p)
        g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        # coloured icons (purple, blue) are not bright in grey: use the brightest channel
        if float(g.std()) < 15 or float((crop.max(axis=2) > 150).mean()) < 0.03:
            return False
    return True


def save_templates(path: Path, items: list[tuple[str, np.ndarray]]) -> None:
    arrays = {f"{t.replace(' ', '_')}__{i:02d}": img for i, (t, img) in enumerate(items)}
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **arrays)


# --- choosing (for the agent's betting style: many balls, bets around 31; FACTS V25/V41 texts) ------------------
OFFER_VALUE = {
    # Bet Limit levels first (token simulator 2026-12-03, sim/token_sim.py LEVEL_VALUES, 300 runs: 8.40 mean days
    # and day 9 cleared 55 % vs 8.25 / 47 % with ball slots ranked above levels). A level doubles every later bet.
    "COLLECTOR": 60,          # +2 ball slots (breaks the rightmost Memento)
    "SMALL COLLECTION": 55,   # +1 ball slot
    "GOLDEN EGG": 50,         # +1 multiplier to outside bets (Black / Dozen are the planner's growth bets)
    # +3 Bet Limit levels (x8) on the last spin, -1 (x0.5) on the others (V41, measured V67). Simulator, 300 runs:
    # days 9-10 cleared in 87 runs with it vs 2 without, same mean; the only way past 10M found so far.
    "LATE GAME PLAYER": 95,
    "BAD LUCK CHARM": 25,     # rarer items more often (no effect without buying)
    "FREE FRIDAY": 25,        # 2 free Mementos in the Market (not bought yet)
    "FAST CHARGER": 20,
    "SALESMAN": 20,
    "FAST FORWARD": -10,      # +1 Bet Limit level each day end, but one spin less every day: fewer multi-ball spins
    "AUTO PILOT": -5,         # locks the Bet Limit upgrade machine: the planner's main lever
    "DOUBLE OR NOTHING": 0,   # only the first ball launches: throws away the extra balls
    "CHILI PEPPERS": 0,       # needs the heat-pocket CONVERT screen (not handled yet)
    "DYNAMITE": -100,         # adds a Death Pocket
    # Seen in runs 13-22 (data/offers, FACTS V68); descriptions partly hidden on the card, values from the visible text.
    "LONGER LIFE": 86,        # every day has +1 spin (the downside concerns the Relaunch button, which the agent skips)
    "PILE UP": 92,            # +1 Bet Limit level
    "INVESTMENT": 90,         # +2 Bet Limit levels, lose 50 % of cash (the simulator: worth it on every day)
    "QUICK TIP": 70,          # +4 tokens (about one Level Up mid-run)
    "EXTRA ROUND": 40,        # Showdown days have +1 spin
    "BORROWED TIME": 40,      # +2 spins today; the rest of the text (a cost) is hidden
    "MAGIC MIRROR": 15,       # the next offer chosen triggers twice
    "BINGO": 10,              # double tokens, lose 50 % of something (hidden)
    "DOUBLE REWARD": 5,       # after-payout effects trigger twice (the agent has none)
    "SURGERY KIT": 5,         # three Mementos (not used yet)
    "FRAGILE": 5,             # +1 token when a Memento ... (not used yet)
    "VOUCHER": 0,             # free first Market reroll each spin (the agent does not reroll)
    "DUCT TAPE": 0,           # Mementos restored ... (not used yet)
    "CABLE CONNECTION": 0,    # changes when the Bet Limit Upgrade Machine unlocks: risk to Level Up
    "BIG BANG": 0,            # unlimited Relaunch, transforms ... (unknown)
    "KEYCHAIN": -20,          # +1 Memento slot but lose all tokens
    "SWITCH SIDES": -50,      # needs a pocket-choice screen (not handled)
    "TRIDENT": -50,           # needs a pocket-choice screen (not handled)
    "GOLD MINING": -50,       # needs a pocket-choice screen (not handled)
    "PAINT JOB": -100,        # turns black pockets red: the agent's growth bet is Black
}
SLOTS = {"COLLECTOR": 2, "SMALL COLLECTION": 1}
# Bet Limit levels gained at once (card texts; run25: Investment on day 7 -> the screen showed Lv.11 where the agent
# tracked Lv.9). Fast Forward's +1 per day end is applied in RunState.new_day.
LEVELS = {"INVESTMENT": 2, "PILE UP": 1}


def choose(cards: list[CardRead]) -> int | None:
    """Index of the card to take, or None for "I'll Answer Later" (nothing known and worth taking)."""
    best, idx = 0, None
    for i, c in enumerate(cards):
        if c.title is None:
            continue
        v = OFFER_VALUE.get(c.title, -1)
        if v > best:
            best, idx = v, i
    return idx
