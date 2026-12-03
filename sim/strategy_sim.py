"""Monte Carlo of whole runs under the confirmed rules, to compare decision policies offline (PLAN.md v4 §8.5).

usage (dev venv): python -m sim.strategy_sim [--runs 2000] [--seed 0]

Rules used (FACTS): 38 pockets; a bet wins if any ball lands on it, paying stake*mult*f(hits) with f = 1, 1.25, 1.5
(measured from logged wins); winning stakes stay; day targets 200, 500, 2,000, 8,000, 30K, 150K, 500K, 2M (V29/V45);
3 spins a day; cashback per spin = 10 % of the paid amount + 1 token (V21/V30); Bet Limit 250 * 2^(level-1), one
Level Up per day costing `level` tokens (V32/V46); balls 2-3 tokens, up to 3 slots (V23); a Death Pocket from day 5 on
(V37); Health Insurance: +2 spins once per run (V44); day reward ~3 tokens (V11/V21, simplified).
Not modelled: items, offers, heat pockets, relaunch. Numbers from this simulator are for comparing policies, not
predictions of real results (fidelity not measured yet).
"""

from __future__ import annotations

import argparse
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))

from tyg.decision.day_planner import OPTIONS_31, BetOption, Day, Planner, hit_bonus  # noqa: E402
from tyg.play.state import TARGETS  # noqa: E402

BY_LABEL = {o.label: o for o in OPTIONS_31} | {"31 34 Split": BetOption("31 34 Split", 17, 2)}
POCKETS_31 = {"Black": set(range(1, 37)) & {2, 4, 6, 8, 10, 11, 13, 15, 17, 20, 22, 24, 26, 28, 29, 31, 33, 35},
              "3rd Dozen": set(range(25, 37)), "31 - 36 Six Line": set(range(31, 37)),
              "31 32 34 35 Corner": {31, 32, 34, 35}, "31 Straight": {31}, "31 34 Split": {31, 34}}
DEATH = 0  # the agent puts the Death Pocket on 0


CAL: dict[str, float] = {}  # measured per-spin win rates (set in main)
LATE_GAME_FROM: int | None = None  # day from which the run holds Late Game Player (--late-game DAY)
PITY: dict[str, list[float]] = {}  # measured win rate after 0, 1, 2, 3+ lost spins (FACTS V72; set in main)


def spin(rng: random.Random, stakes: dict[str, float], balls: int, death: bool, streak: int = 0) -> float:
    """Returns the cash won (stakes that lost are removed from `stakes`)."""
    lands = [rng.randrange(38) for _ in range(balls)]  # 0..36, 37 = 00
    if death and DEATH in lands:
        stakes.clear()
        return 0.0
    won = 0.0
    for label in list(stakes):
        rate = PITY[label][min(streak, len(PITY[label]) - 1)] if label in PITY else CAL.get(label)
        if rate is not None:  # measured rate for this spot (pity: grows with the loss streak, FACTS V72)
            if rng.random() < rate:
                won += stakes[label] * BY_LABEL[label].mult
            else:
                del stakes[label]
            continue
        h = sum(1 for p in lands if p in POCKETS_31[label])
        if h:
            won += stakes[label] * BY_LABEL[label].mult * hit_bonus(h)
        else:
            del stakes[label]
    return won


def baseline_choice(owed: float, w: float, cap: float) -> str | None:
    stake = min(w, cap)
    need = owed - w
    for o in (*OPTIONS_31[:4], BetOption("31 34 Split", 17, 2), OPTIONS_31[4]):
        if stake * o.mult >= need:
            return o.label
    return OPTIONS_31[-1].label


def play_run(rng: random.Random, policy: str, planner: Planner) -> int:  # noqa: C901
    cash, tokens, paid, level, balls, slots = 25.0, 4, 100.0, 1, 1, 3
    stakes: dict[str, float] = {}
    insurance = True
    day = 1
    tray_cash, tray_tok = 0.0, 0
    streak = 0  # consecutive lost spins (pity), carries over between days
    while day in TARGETS:
        total = TARGETS[day]
        spins = 3
        leveled = False
        while True:
            cash += tray_cash
            tokens += tray_tok
            tray_cash, tray_tok = 0.0, 0
            # upgrades: balls first, then the Bet Limit
            while balls < slots and tokens >= 3 and rng.random() < 0.8:
                tokens -= rng.choice((2, 3))
                balls += 1
            if not leveled and tokens >= level and (policy == "planner" or cash + sum(stakes.values()) > 250 * 2 ** (level - 1)):
                tokens -= level
                level += 1
                leveled = True
            cap = 250.0 * 2 ** (level - 1)
            late = LATE_GAME_FROM is not None and day >= LATE_GAME_FROM
            spin_cap = cap * (8 if spins <= 1 else 0.5) if late else cap  # Late Game Player (V41/V67)
            owed = total - paid
            w = cash + sum(stakes.values())
            if spins == 0:
                if w >= owed:
                    cash, stakes = w - owed, {}
                    paid = total
                    break
                if insurance:
                    insurance, spins = False, 2
                    continue
                return day - 1
            if policy == "baseline":
                if w >= owed:
                    cash, stakes, paid = w - owed, {}, total
                    break
                label = baseline_choice(owed, w, spin_cap)
                kind = "bet"
            else:
                nxt = TARGETS.get(day + 1, total * 3.5)
                today = Day(owed, spins, balls, cap, 0.1 * paid, 1 if day >= 5 else 0, total / 12, late, streak)
                late2 = LATE_GAME_FROM is not None and day + 1 >= LATE_GAME_FROM
                tomorrow = Day(max(nxt - total, 1), 3, balls, cap * 2, 0.1 * total, 1 if day >= 4 else 0, nxt / 12,
                               late2)
                a = planner.decide(w, today, tomorrow)
                kind, label = a.kind, (a.option.label if a.option else None)
                if kind == "secure":
                    cash, stakes, paid = w - owed, {}, total
                    break
                if kind == "squeeze":
                    pay = owed - total / 12
                    cash, stakes = w, {}
                    cash -= pay
                    paid += pay
                    kind, label = "skip", None
            if kind == "bet" and label:
                cash += sum(v for k, v in stakes.items() if k != label)
                stakes = {k: v for k, v in stakes.items() if k == label}
                add = max(min(cash, spin_cap - sum(stakes.values())), 0.0)
                stakes[label] = stakes.get(label, 0.0) + add
                cash -= add
            if kind in ("skip", "chip"):
                cash += sum(stakes.values())
                stakes = {}
            if not stakes and cash >= 1:  # one chip so the lever works ("chip": on straight 31, builds the streak)
                stakes["31 Straight" if kind == "chip" else "Black"] = 1.0
                cash -= 1.0
            if not stakes:
                spins = 0
                continue
            before = cash + sum(stakes.values())
            cash += spin(rng, stakes, balls, death=day >= 5, streak=streak)
            streak = 0 if cash + sum(stakes.values()) > before else streak + 1
            spins -= 1
            tray_cash += 0.1 * paid
            tray_tok += 1
        day += 1
        tray_tok += 3
    return day - 1


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--measured", action="store_true", help="use knowledge/bet_calibration.json win rates")
    ap.add_argument("--late-game", type=int, default=None, metavar="DAY", help="hold Late Game Player from DAY on")
    ap.add_argument("--today-weight", type=float, default=0.1, help="planner credit for clearing today")
    a = ap.parse_args()
    global LATE_GAME_FROM
    LATE_GAME_FROM = a.late_game
    from tyg.play.agent import load_calibration, load_pity

    cal = load_calibration() if a.measured else {}
    CAL.update({k: (w + 1) / (n + 2) for k, (n, w) in cal.items() if n >= 10})
    if a.measured:
        PITY.update(load_pity())
    print("late game player from day:", LATE_GAME_FROM, "| pity:", {k: [round(x, 2) for x in v] for k, v in PITY.items()})
    print("odds:", "measured " + str({k: round(v, 2) for k, v in CAL.items()}) if CAL else "uniform pockets")
    planners = {"baseline": None,
                "planner": Planner(allin_only=True, grid=120, calibration=cal, today_weight=a.today_weight),
                "pity": Planner(allin_only=True, grid=120, calibration=cal, today_weight=a.today_weight,
                                pity=dict(PITY))}
    for policy, planner in planners.items():
        rng = random.Random(a.seed)
        days = [play_run(rng, "baseline" if planner is None else "planner", planner) for _ in range(a.runs)]
        dist = {d: days.count(d) for d in sorted(set(days))}
        print(f"{policy:9s} mean days cleared {statistics.mean(days):.2f}  median {statistics.median(days)}  "
              f"reach day 5+: {sum(d >= 4 for d in days) / len(days):.1%}  distribution {dist}")


if __name__ == "__main__":
    main()
