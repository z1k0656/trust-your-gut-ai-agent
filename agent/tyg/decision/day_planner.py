"""Day planner (PLAN.md v4 §8.2, decision engine v1): choose each spin's bet and the pay timing by looking ahead.

The question every room turn is: with W money (cash + stakes the agent can take back), R still owed today, n spins left,
k balls, a Bet Limit cap, a cashback per spin and d Death Pockets, which action gives the best chance to clear today
AND be in shape for tomorrow?

Model (confirmed facts unless marked):
* A ball lands on one of 38 pockets uniformly (board chances, FACTS V18/A8). Balls are independent (A7, assumed).
* A bet covering c pockets with multiplier m and stake s wins if ANY ball lands on it: s*m*f(h) for h hits, with
  f(1)=1, f(2)=1.25, f(3+)=1.5 (measured from 40 logged wins, runs 02-12: ratios 35 / 43.75 / 52.5 on straights,
  17 / 21.25 / 25.5 on splits). A winning stake stays on the table (V20), so it remains part of W.
* Any ball in a Death Pocket loses every bet on the table (V37/V48).
* Cashback per spin = 10 % of the amount paid toward the target (V30, A17); it is collected the next turn.
* Paying the rest of the target ends the day at once (A16). Paying all but the last PAY step keeps the day going,
  so the remaining spins still earn cashback ("squeeze": run 01's winning trick).

Value: today's dynamic program over (spins left, wealth) maximises E[V_tomorrow(wealth after paying)], where V_tomorrow
is the same dynamic program for the next day's target and a terminal value that grows slowly with leftover wealth.
So it neither gambles when a safe bet clears the day nor plays timid when only a bold bet can.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

POCKETS = 38
Value = Callable[[float, int], float]  # (wealth or leftover, loss streak) -> value
Terminal = Callable[[float, int], float]


@dataclass(frozen=True)
class BetOption:
    label: str       # tooltip title of the spot
    mult: int        # payout multiplier per hit (board, V18/V27)
    pockets: int     # pockets covered


# Spots that all contain 31 and never the Death Pocket the agent picks (a green pocket).
OPTIONS_31 = (BetOption("Black", 1, 18), BetOption("3rd Dozen", 2, 12), BetOption("31 - 36 Six Line", 5, 6),
              BetOption("31 32 34 35 Corner", 8, 4), BetOption("31 Straight", 35, 1))


def hit_bonus(h: int) -> float:
    return 1.0 if h <= 1 else (1.25 if h == 2 else 1.5)


@dataclass(frozen=True)
class Day:
    owed: float          # still owed today (total - paid)
    spins: int           # spins left today
    balls: int
    cap: float           # Bet Limit (max total stake on the table)
    cashback: float      # per spin, at the current paid amount
    death: int = 0       # Death Pockets on the wheel
    step: float = 0.0    # PAY step (total / 12): the squeeze keeps one step unpaid
    late_game: bool = False  # Late Game Player: Bet Limit +3 levels (x8) on the last spin, -1 level (x0.5) before
    streak: int = 0          # consecutive lost spins of the Highest Bet so far (pity, FACTS V72)
    bonus: dict | None = None  # label -> (add, factor) from owned Mementos (decision/mementos.py)
    sure_black: bool = False   # Sealed Contract with 3+ balls: the first ball always lands on Black

    def mult(self, o: BetOption) -> float:
        """Effective payout multiplier of a one-spot bet: (base + Memento adds) x Memento factors."""
        add, x = (self.bonus or {}).get(o.label, (0.0, 1.0))
        return (o.mult + add) * x

    def cap_at(self, n: int) -> float:
        """Bet Limit with n spins left (V41/V67: stakes measured at exactly x0.5 and x8 of the base limit)."""
        if not self.late_game:
            return self.cap
        return self.cap * (8.0 if n <= 1 else 0.5)


@dataclass
class Action:
    kind: str                     # "bet", "secure" (pay the rest), "squeeze" (pay all but one step), "skip"
    option: BetOption | None = None
    stake: float = 0.0
    value: float = 0.0
    alternatives: list[tuple[str, float]] = field(default_factory=list)  # (description, value), best first

    def describe(self) -> str:
        if self.kind == "bet" and self.option:
            return f"bet {self.stake:,.0f} on {self.option.label} (x{self.option.mult} base)"
        return self.kind


def calibrated_dist(p_win: float, balls: int, death: int) -> list[tuple[float, int]]:
    """Measured per-spin win rate (knowledge/bet_calibration.json) with the Death Pocket risk on top."""
    p_death = 1.0 - (1.0 - death / POCKETS) ** balls if death else 0.0
    return [((1 - p_death) * p_win, 1), ((1 - p_death) * (1 - p_win), 0)] + ([(p_death, -1)] if death else [])


def outcome_dist(option: BetOption, balls: int, death: int) -> list[tuple[float, int]]:
    """[(probability, hits)] for one spin; hits = -1 means a Death Pocket wiped the table."""
    p_hit = option.pockets / POCKETS
    p_death = death / POCKETS
    p_other = 1.0 - p_hit - p_death
    out = []
    p_no_death = 0.0
    for h in range(balls + 1):
        p = math.comb(balls, h) * p_hit ** h * p_other ** (balls - h)
        out.append((p, h))
        p_no_death += p
    if death:
        out.append((max(1.0 - p_no_death, 0.0), -1))
    return out


def _describe(kind: str, o: BetOption | None, s: float) -> str:
    return f"{s:,.0f} on {o.label}" if kind == "bet" and o else kind


class Planner:
    """Dynamic program on a wealth grid. The grid is relative to the target, so it works for every day."""

    def __init__(self, options: tuple[BetOption, ...] = OPTIONS_31, grid: int = 200,
                 fractions: tuple[float, ...] = (0.25, 0.5, 1.0), allin_only: bool = False,
                 calibration: dict[str, tuple[int, int]] | None = None, min_spins: int = 10,
                 today_weight: float = 0.1, pity: dict[str, list[float]] | None = None):
        self.today_weight = today_weight  # value of clearing today on top of tomorrow's chances (see decide)
        # pity: label -> per-spin win rate after 0, 1, 2, 3+ consecutive losses (measured, FACTS V72). The game gives
        # the Highest Bet's pockets +15 points per consecutive loss, so a cheap losing chip makes the next All In
        # far likelier to hit: straight 31 wins 14 / 41 / 57 / 73 %.
        self.pity = pity or {}
        self.k_max = max((len(v) for v in self.pity.values()), default=1) - 1
        # calibration: label -> (spins, wins) measured in real play; used instead of the uniform pocket model
        # (the real game lands small bets far more often than the board's chances say, FACTS V65).
        self.calibration = {k: (w + 1) / (n + 2) for k, (n, w) in (calibration or {}).items() if n >= min_spins}
        self.options = options
        self.grid = grid
        self.fractions = fractions
        self.allin_only = allin_only  # the agent can only place All In (everything up to the cap) or one chip
        self._exclude: frozenset[str] = frozenset()  # spots locked today (decide's `exclude`)

    # --- one day ---------------------------------------------------------------------------------------------
    def _next_k(self, k: int, won: bool) -> int:
        return 0 if won else min(k + 1, self.k_max)

    def win_rate(self, label: str, k: int) -> float | None:
        """Measured win rate of `label` at loss streak k (None: use the calibration / pocket model)."""
        t = self.pity.get(label)
        return t[min(k, len(t) - 1)] if t else self.calibration.get(label)

    def solve(self, day: Day, terminal: Terminal) -> Callable[[int, float, int], float]:
        """value(n, w, k): best expected terminal value with n spins left, wealth w and loss streak k."""
        # Base cap, not the Late Game x8: a wider grid is too coarse near the target; bigger wins saturate at the top.
        hi = max(4.0 * day.owed, day.owed + 4.0 * day.cap, 1.0)
        unit = hi / self.grid
        xs = [i * unit for i in range(self.grid + 1)]
        ks = range(self.k_max + 1)

        def interp(table: list[float], w: float) -> float:
            if w <= 0:
                return table[0]
            x = w / unit
            if x >= self.grid:
                return table[-1]
            i = int(x)
            f = x - i
            return table[i] * (1 - f) + table[i + 1] * f

        # n = 0: pay now or fail
        tables = [[[terminal(w - day.owed, k) if w >= day.owed else 0.0 for w in xs] for k in ks]]
        for n in range(1, day.spins + 1):
            prev = tables[-1]

            def vprev(x: float, k2: int, p=prev) -> float:
                return interp(p[k2], x)

            tables.append([[self.ranked(day, n, w, k, vprev, terminal)[0][0] for w in xs] for k in ks])

        def value(n: int, w: float, k: int) -> float:
            return interp(tables[max(0, min(n, len(tables) - 1))][min(k, self.k_max)], w)

        return value

    def _stakes(self, day: Day, n: int, w: float, o: BetOption) -> set[float]:
        cap = day.cap_at(n)
        if self.allin_only:
            s = min(cap, w)
            return {s} if s >= 1 else set()
        stakes = {min(cap, w * f) for f in self.fractions}
        need = day.owed - w
        if need > 0:  # bold play: just enough that one hit covers the rest
            stakes.add(min(cap, w, need / o.mult))
        return {s for s in stakes if s >= 1}

    def ranked(self, day: Day, n: int, w: float, k: int, vprev: Value, terminal: Terminal
               ) -> list[tuple[float, str, BetOption | None, float]]:
        """All actions at n spins left, wealth w and loss streak k, best first: (value, kind, option, stake)."""
        acts: list[tuple[float, str, BetOption | None, float]] = []
        cb = day.cashback
        if w < 1.0:
            # No money and nothing on the table: the lever does nothing without a bet (V62), so the day is over.
            return [(terminal(w - day.owed, k) if w >= day.owed else 0.0, "stuck", None, 0.0)]
        if w >= day.owed:
            acts.append((terminal(w - day.owed, k), "secure", None, 0.0))
        # One chip, just to spin (and collect cashback): on Black it usually wins (resets the streak); on straight 31
        # it usually loses, which builds the streak for a later All In ("chip").
        for kind, label, mult in (("skip", "Black", 1), ("chip", "31 Straight", 35)):
            if label in self._exclude:
                continue
            p = self.win_rate(label, k)
            if p is None:
                p = 1.0 - (1.0 - (18 if label == "Black" else 1) / POCKETS) ** day.balls
            mult = (mult + (day.bonus or {}).get(label, (0.0, 1.0))[0]) * (day.bonus or {}).get(label, (0.0, 1.0))[1]
            if label == "Black" and day.sure_black:
                p = 1.0
            acts.append((p * vprev(w + mult + cb, self._next_k(k, True))
                         + (1 - p) * vprev(w - 1 + cb, self._next_k(k, False)), kind, None, 1.0))
        for o in self.options:
            if o.label in self._exclude:
                continue
            p = self.win_rate(o.label, k)
            if o.label == "Black" and day.sure_black:
                p = 1.0  # Sealed Contract: only a Death Pocket can still wipe it
            dist = calibrated_dist(p, day.balls, day.death) if p is not None else outcome_dist(o, day.balls, day.death)
            m = day.mult(o)
            for s in self._stakes(day, n, w, o):
                v = 0.0
                for p, h in dist:
                    w2 = w - s if h <= 0 else w + s * m * h * hit_bonus(h)
                    v += p * vprev(w2 + cb, self._next_k(k, h > 0))
                acts.append((v, "bet", o, s))
        acts.sort(key=lambda t: -t[0])
        return acts

    # --- decision --------------------------------------------------------------------------------------------
    def decide(self, w: float, today: Day, tomorrow: Day | None = None, tomorrow_reward: float = 0.0,
               exclude: frozenset[str] = frozenset()) -> Action:
        """Best action now with wealth w. tomorrow=None: leftover wealth is valued directly. `exclude`: spots that
        cannot be bet on today (Showdown lock, V69); left out of today's spins, not tomorrow's."""
        self._exclude = frozenset()
        if tomorrow is not None:
            v_next = self.solve(tomorrow, lambda left, k: 1.0 + 0.05 * min(left / max(tomorrow.owed, 1.0), 4.0))

            def terminal(left: float, k: int) -> float:
                # Mainly the chance to clear tomorrow too (the loss streak carries over), plus a small credit for
                # clearing today, so a hopeless tomorrow does not make every bet worth 0 (run23 day 9).
                return self.today_weight + v_next(tomorrow.spins, left + tomorrow_reward, k)
        else:
            def terminal(left: float, k: int) -> float:
                return 1.0 + 0.05 * min(left / max(today.owed, 1.0), 4.0)
        self._exclude = exclude
        try:
            return self._decide_today(w, today, terminal)
        finally:
            self._exclude = frozenset()

    def _decide_today(self, w: float, today: Day, terminal: Terminal) -> Action:
        k0 = min(today.streak, self.k_max)
        if today.spins <= 0:
            return Action("secure" if w >= today.owed else "stuck",
                          value=terminal(w - today.owed, k0) if w >= today.owed else 0.0)
        value = self.solve(today, terminal) if today.spins > 1 else None

        def vprev(x: float, k: int) -> float:
            if today.spins - 1 == 0 or value is None:
                return terminal(x - today.owed, k) if x >= today.owed else 0.0
            return value(today.spins - 1, x, k)

        acts = self.ranked(today, today.spins, w, k0, vprev, terminal)
        if w >= today.owed and today.step > 0 and today.owed > today.step:
            # Squeeze: pay all but one step now, then keep playing this day with the smaller debt and a cashback
            # that grew by 10 % of the payment (run 01's trick). Valued by solving the rest of the day again.
            paid = today.owed - today.step
            rest = Day(owed=today.step, spins=today.spins, balls=today.balls, cap=today.cap,
                       cashback=today.cashback + 0.10 * paid, death=today.death, step=0.0, late_game=today.late_game,
                       streak=today.streak, bonus=today.bonus, sure_black=today.sure_black)
            v_rest = self.solve(rest, terminal)
            acts.append((v_rest(today.spins, w - paid, k0), "squeeze", None, 0.0))
            acts.sort(key=lambda t: -t[0])
        v, kind, o, s = acts[0]
        return Action(kind, o, s, v, [(_describe(k, oo, ss), round(vv, 4)) for vv, k, oo, ss in acts[:5]])
