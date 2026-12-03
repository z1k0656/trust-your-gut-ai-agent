"""Payout model check: effective multipliers of logged winning spins against tyg.decision.mementos.bet_bonus.

usage (dev venv): python -m eval.payout [--values]

Each winning one-spot spin in data/runs/*/events.jsonl gives mult = payout / stake (`mult` in spin_result since
2026-12-03; older runs: (cash - cash_before) / stake). The owned Mementos are rebuilt from the run's start state and
buy_memento events (newer spin_results log them). The number of balls that landed on the bet is not logged, so a
prediction counts as right if (base + add) * factor * ball_factor(h) matches for some h in 1..balls (FACTS V61).
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))

from tyg.decision.mementos import Ctx, bet_bonus  # noqa: E402
from tyg.decision.payout import HIGHEST_BET, launched_balls, possible_mults  # noqa: E402

BASE = {"31 Straight": 35.0, "31 34 Split": 17.0, "31 32 34 35 Corner": 8.0, "31 - 36 Six Line": 5.0,
        "Black": 1.0, "3rd Dozen": 2.0, "Red": 1.0}


@dataclass
class Win:
    run: str
    day: int
    spot: str
    stake: int
    mult: float
    owned: list[str]
    balls: int
    ball_names: list[str]
    tokens: int
    slots: int
    streak: int
    extra: dict = field(default_factory=dict)


def load(runs_dir: Path = ROOT / "data" / "runs") -> list[Win]:
    out: list[Win] = []
    for p in sorted(runs_dir.glob("run*/events.jsonl")):
        owned: list[str] = []
        names: list[str] = []
        seen_ball: str | None = None
        balls, slots, tokens, streak = 1, 5, 0, 0
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            k = e.get("kind")
            if k == "start":
                st = e.get("state", {})
                owned = list(st.get("mementos", []))
                names = list(st.get("ball_names", []))
                balls, slots = st.get("balls", 1), st.get("memento_slots", 5)
                streak = st.get("win_streak", 0)
            elif k == "aim" and str(e.get("label", "")).startswith("Market Ball") and e.get("ok"):
                seen_ball = (e.get("seen") or [None])[-1]
            elif k == "buy" and e.get("ok") and str(e.get("basket", "")).startswith("Market Ball"):
                nm = e.get("name") or seen_ball
                if nm:
                    names.append(nm)
                balls = e.get("balls", balls + 1)
                seen_ball = None
            elif k == "buy_memento" and e.get("ok"):
                owned.append(e["name"])
                if e["name"] == "RED PHONE":
                    slots += 1
                elif e["name"] == "TRASH CAN":
                    slots += 2
            elif k == "spin_result":
                if "mementos" in e:
                    owned, balls = list(e["mementos"]), e.get("balls", balls)
                if "ball_names" in e:
                    names = list(e["ball_names"])
                st = {s: v for s, v in (e.get("stakes") or {}).items() if v > 0}
                before, cash = e.get("cash_before"), e.get("cash")
                if e.get("won") and len(st) == 1 and before is not None and cash is not None:
                    (spot, stake), = st.items()
                    out.append(Win(p.parent.name, e.get("day", 0), spot, stake, (cash - before) / stake,
                                   list(owned), balls, list(names), tokens, slots, streak))
                streak = streak + 1 if e.get("won") else 0
                tokens = e.get("tokens") or tokens
    return out


def predictions(w: Win) -> list[float]:
    """Every multiplier the model allows for this win: any subset of the launched balls may have landed on the bet
    (which did is not logged), each counted and adding by its own rule (tyg.decision.payout)."""
    base = BASE.get(w.spot)
    if base is None:
        return []
    out: set[float] = set()
    balls = launched_balls(w.ball_names, w.balls)
    hb = [m for m in w.owned if m in HIGHEST_BET]
    spot = [m for m in w.owned if m not in HIGHEST_BET]
    post_opts = {a for a, _ in bonus_variants(w, hb)}
    for add, x in bonus_variants(w, spot):
        for post in post_opts:
            out.update(possible_mults(base, add, x, w.spot, balls, post))
    return sorted(out)


def bonus_variants(w: Win, items: list[str]) -> set[tuple[float, float]]:
    """bet_bonus of `items` over the inputs the log does not pin down: tokens before the spin (logged after it,
    +-2), Calculator charged or recharging, Fuzzy Dice's roll 1..7, the win streak, Red Peppers' red count."""
    out: set[tuple[float, float]] = set()
    calc = "CALCULATOR" in items
    fuzzy = "FUZZY DICE" in items
    peppers = "RED PEPPERS" in items and w.spot in ("31 Straight", "31 34 Split", "31 32 34 35 Corner",
                                                         "31 - 36 Six Line")
    for t in range(max(w.tokens - 2, 0), w.tokens + 3):
        for streak in {w.streak, max(w.streak - 1, 0)}:
            c = Ctx(tokens=t, memento_slots=w.slots, mementos=len(w.owned), balls=w.balls, win_streak=streak)
            add, x = bet_bonus(items, w.spot, c)
            if calc:
                add -= 2 * t / 4  # bet_bonus averages it; the spin had it charged (+2 a token) or not (+0)
            for ca in ((0.0, 2.0 * t) if calc else (0.0,)):
                for fz in (range(1, 8) if fuzzy else (4,)):
                    # Red Peppers counts Red pockets: Death Pockets and pocket-changing balls take some (14-18 seen)
                    for rp in (range(-4, 1) if peppers else (0,)):
                        out.add((add + ca + (fz - 4 if fuzzy else 0) + rp, x))
    return out


def main() -> None:
    wins = load()
    for a in sys.argv:
        if a.startswith("--order="):
            import tyg.decision.payout as pm

            pm.ORDER = a.split("=", 1)[1]
    if "--values" in sys.argv:  # plain wins (no Mementos): ratio to the base, by the balls owned
        vals = defaultdict(lambda: defaultdict(int))
        for w in wins:
            if not w.owned and w.spot in BASE:
                key = (w.spot, ",".join(sorted(set(w.ball_names))) or "-")
                vals[key][round(w.mult / BASE[w.spot], 3)] += 1
        for key, d in sorted(vals.items()):
            print(key, sorted(d.items()))
        return
    by_item: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    ok = n = 0
    for w in wins:
        preds = predictions(w)
        if not preds:
            continue
        hit = any(abs(p - w.mult) <= 0.02 * max(w.mult, 1) for p in preds)
        n += 1
        ok += hit
        for m in w.owned or ["(none)"]:
            by_item[m][0] += hit
            by_item[m][1] += 1
        if not hit and "--misses" in sys.argv:
            print(f"  MISS {w.run} d{w.day} {w.spot} x{w.mult:.2f} balls={w.balls} tok={w.tokens} "
                  f"preds={[round(p, 2) for p in preds]} {w.owned}")
    print(f"payout model: {ok}/{n} winning spins explained")
    for m, (h, t) in sorted(by_item.items(), key=lambda kv: kv[1][0] / kv[1][1]):
        print(f"  {m:22s} {h}/{t}")


if __name__ == "__main__":
    main()
