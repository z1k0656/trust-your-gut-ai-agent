"""Payout of a one-spot bet with balls (docs/ENDLESS_PLAN.md 4.2), fitted on logged wins (eval/payout.py).

Measured (2026-12-03, ~380 winning spins, runs 13-46):
- ball factor: x(1 + 0.5 (h - 1)) for h balls landing on the bet (straights show 1, 1.5, 2, 2.5, 3; guide agrees;
  FACTS V61's x1.25 for 2 hits was a Sleeping Ball);
- Sleeping Ball: x1.25 while it sits in a slot (it is not launched); every x1.25 / x1.875 win had one;
- Mementos' "+N" add to the base, "xN" multiply the sum (Mouse Trap on Black: (1+5) x 1.25; with Empty Frame
  (1+5) x 2 x 1.5), the ball factor applies last;
- ball rules below from the COLLECTION texts (knowledge/items.json); Evil Eye's x3 count and Spiky's +2 seen in data.

Which balls landed on the bet is not visible, so `possible_mults` lists every outcome; `expected_mult` averages them
for the planner with a simple per-ball landing chance.
"""

from __future__ import annotations

import difflib
import itertools
import json
from functools import lru_cache
from pathlib import Path

KNOWLEDGE = Path(__file__).resolve().parents[3] / "knowledge" / "items.json"
SLEEPING = "SLEEPING BALL"
DEFAULT = "DEFAULT BALL"


@lru_cache(maxsize=1)
def _ball_names() -> tuple[str, ...]:
    try:
        return tuple(json.loads(KNOWLEDGE.read_text(encoding="utf-8"))["balls"])
    except (OSError, KeyError, ValueError):
        return ()


def normalize(name: str) -> str:
    """Known ball name for a (possibly misread) panel title: "SLLLPI?B BALL" -> "SLEEPING BALL"."""
    known = _ball_names()
    if name in known or not known:
        return name
    # The old reader garbled letters but kept the length ("SLLLPI?B BALL"): prefer names of about the same length,
    # or "SPIKY BALL" wins on shared letters.
    same = [k for k in known if abs(len(k) - len(name)) <= 1]
    m = difflib.get_close_matches(name, same, n=1, cutoff=0.4) or difflib.get_close_matches(name, known, n=1,
                                                                                            cutoff=0.6)
    return m[0] if m else name


def launched_balls(names: list[str], n_balls: int) -> list[str]:
    """The balls in the slots: the named ones bought, the rest default balls (the run starts with one)."""
    named = [normalize(n) for n in names][: max(n_balls - 1, 0)]
    return named + [DEFAULT] * max(n_balls - len(named), 0)


def _count(ball: str, spot: str, alone: bool) -> int:
    if ball == "HEAVY BALL":
        return 2
    if ball == "EVIL EYE BALL" and "Straight" in spot:
        return 3
    if ball == "BILLIARD BALL" and alone:
        return 3
    return 1


def _add(ball: str, spot: str) -> float:
    if ball == "SPIKY BALL" and spot == "Black":
        return 2.0
    if ball in ("WIRE BALL",):
        return 1.0
    if ball == "BLACKBERRY BALL" and spot == "Black":
        return 1.0  # +1 per landing, kept: the running total is not tracked yet
    if ball == "LIGHTBULB BALL" and spot in ("Black", "3rd Dozen", "Red"):
        return 5.0
    return 0.0


def _copies(ball: str, spot: str) -> int:
    if ball == "YIN YANG BALL":
        return 1
    if ball == "MUSHROOM BALL" and spot == "Black":
        return 3
    return 0


ORDER = "split"  # "split": ((base + spot adds) x bf + Highest-Bet adds) x x;  "base_bf" / "all_bf": one add

# Mementos whose text says "+N Multiplier to Highest Bet": their bonus comes after the ball factor (Mouse Trap on
# Black paid 7, 7.5, 8 = 1 x bf + 5). Spot bonuses ("to all Bet Spots / Inside Bets / Black") are scaled by it.
HIGHEST_BET = {"MOUSE TRAP", "MATCHBOX", "CALCULATOR", "FUZZY DICE", "BOXING GLOVES", "CHATTERING TEETH",
               "JACK-O'-LANTERN"}


def _combine(base: float, add: float, x: float, sleep: float, bf: float, post: float = 0.0) -> float:
    if ORDER == "split":
        return ((base + add) * bf + post) * x * sleep
    if ORDER == "base_bf":
        return (base * bf + add + post) * x * sleep
    return (base + add + post) * x * sleep * bf


def possible_mults(base: float, add: float, x: float, spot: str, balls: list[str], post: float = 0.0) -> list[float]:
    """Every multiplier for a winning one-spot bet over every non-empty set of launched balls that may have landed
    on the bet (copies may land too). `add`: spot bonuses, `post`: Highest-Bet bonuses (see `ORDER`)."""
    sleep = 1.0 + 0.25 * sum(b == SLEEPING for b in balls)
    launched = [b for b in balls if b != SLEEPING] or [DEFAULT]
    alone = len(launched) == 1
    out: set[float] = set()
    for r in range(1, len(launched) + 1):
        for combo in itertools.combinations(launched, r):
            hits = sum(_count(b, spot, alone) for b in combo)
            bonus = sum(_add(b, spot) for b in combo)
            extra = sum(_copies(b, spot) for b in combo)
            for e in range(extra + 1):  # copies may or may not land on the bet
                h = hits + e
                out.add(round(_combine(base, add + bonus, x, sleep, 1.0 + 0.5 * (h - 1), post), 4))
    return sorted(out)
