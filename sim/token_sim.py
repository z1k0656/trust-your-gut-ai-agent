"""Token budget simulator (2026-12-03): whole runs with the token economy, phone offers and rerolls, to choose how the
agent spends tokens. Betting is the agent's own pity planner; only the token rules differ between policies.

usage (dev venv): python -m sim.token_sim [--runs 300] [--seed 0] [--policies current,levels,...] [--jobs 8]

Rules (FACTS unless marked):
* Day targets 200 ... 75M (state.TARGETS); 3 spins a day; Health Insurance +2 spins once (V44); Death Pocket from day 5.
* Bet Limit 250 * 2^(level-1); one Level Up a day, costing `level` tokens (V32/V46).
* Tokens: +1 per spin and 10 % cashback via the tray (V21/V30); day reward = 3 tokens per unused spin when the target
  is paid, 1 if none are left (V21 "9, 6, 3, 1"; run33: +9 after clearing day 3 with 3 spins left).
* Balls 2-3 tokens (V23), up to the ball slots (3 at start).
* Phone offer from day 2: 3 cards drawn by the frequencies seen in runs 13-33 (OFFER_SEEN), reroll 2 tokens (V25).
  Effects used: Investment +2 levels and -50 % cash, Pile Up +1 level, Late Game Player (x8 last spin, x0.5 others,
  V67), Longer Life +1 spin a day, Fast Forward +1 level each day end and -1 spin a day, Small Collection / Collector
  +1 / +2 ball slots, Quick Tip +4 tokens, Golden Egg +1 multiplier on outside bets, Borrowed Time +2 spins today
  (its cost is hidden: ignored). Every other card does nothing here.
* Win rates: straight 31 / split from the measured pity table (V72, mostly 3 balls) turned into a per-ball rate,
  P(b balls) = 1 - (1 - q_k)^b with q_k fitted at 3 balls (ASSUMED: the ball count was not varied in a test);
  Black and other spots from the board (uniform pockets; Black measured 0.86 with 3 balls = board 0.85).
* Relaunch: one charge a day re-spins a lost bet (the agent's rule), same streak (ASSUMED; 6/17 re-spins won live).
Not modelled: Mementos, Showdown modifiers, heat pockets, Market rerolls. Numbers compare policies; they are not
predictions of live results.
"""

from __future__ import annotations

import argparse
import random
import statistics
import sys
from dataclasses import dataclass, field
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))

from tyg.decision.day_planner import OPTIONS_31, Day, Planner, calibrated_dist, hit_bonus, outcome_dist  # noqa: E402
from tyg.perception.offers import OFFER_VALUE  # noqa: E402
from tyg.play.state import TARGETS  # noqa: E402

# Offer cards seen on 109 offer screens, runs 13-33 (events "offer", best-match title per card), 2026-12-03.
OFFER_SEEN = {
    "GOLDEN EGG": 43, "FAST CHARGER": 27, "FREE FRIDAY": 20, "FAST FORWARD": 19, "DOUBLE OR NOTHING": 17,
    "BAD LUCK CHARM": 13, "CHILI PEPPERS": 13, "SMALL COLLECTION": 13, "DYNAMITE": 12, "BORROWED TIME": 12,
    "FRAGILE": 11, "AUTO PILOT": 10, "SALESMAN": 10, "PAINT JOB": 10, "SWITCH SIDES": 10, "QUICK TIP": 8,
    "TRIDENT": 7, "KEYCHAIN": 7, "EXTRA ROUND": 7, "GOLD MINING": 7, "LATE GAME PLAYER": 6, "BIG BANG": 6,
    "COLLECTOR": 6, "SURGERY KIT": 5, "VOUCHER": 4, "DUCT TAPE": 4, "INVESTMENT": 4, "MAGIC MIRROR": 3,
    "LONGER LIFE": 3, "BINGO": 3, "PILE UP": 3, "DOUBLE REWARD": 2, "CABLE CONNECTION": 2,
}
REROLL_COST = 2
BY_LABEL = {o.label: o for o in OPTIONS_31}
OUTSIDE = ("Black", "3rd Dozen")

# Offer values that put Bet Limit levels first (a level doubles every later bet; a ball slot adds a few % per spin).
# The agent uses these since 2026-12-03 (offers.OFFER_VALUE); OLD_VALUES is the table before, for "current".
LEVEL_VALUES = dict(OFFER_VALUE) | {
    "LATE GAME PLAYER": 95, "PILE UP": 92, "INVESTMENT": 90, "LONGER LIFE": 86, "QUICK TIP": 70,
    "COLLECTOR": 60, "SMALL COLLECTION": 55, "GOLDEN EGG": 50, "BORROWED TIME": 40,
}
OLD_VALUES = dict(OFFER_VALUE) | {
    "COLLECTOR": 90, "SMALL COLLECTION": 85, "GOLDEN EGG": 60, "LATE GAME PLAYER": 88, "PILE UP": 80,
    "INVESTMENT": 55, "QUICK TIP": 50, "BORROWED TIME": 30,
}


@dataclass(frozen=True)
class TokenPolicy:
    name: str
    balls_first: bool = True          # buy balls before the Level Up (the agent's order until 2026-12-03)
    max_balls: int = 99               # never buy past this many balls
    reserve: bool = False             # keep the next Level Up's cost before buying a ball
    reroll_below: int | None = None   # reroll the offer when the best card is worth less than this
    max_rerolls: int = 1              # per day
    offer_values: dict = field(default_factory=lambda: dict(OLD_VALUES))
    secure_first: bool = False        # pay the target as soon as wealth covers it (day reward: 3 tokens/unused spin)
    secure_from: int = 1              # ... from this day on
    secure_until: int = 99            # ... up to this day


def _pity_per_ball(pity3: list[float], balls: int) -> list[float]:
    return [1 - (1 - (1 - (1 - p) ** (1 / 3))) ** balls for p in pity3]


class Rates:
    """Win-rate tables and planners per ball count (the planner and the simulated wheel use the same rates)."""

    def __init__(self, pity3: dict[str, list[float]], today_weight: float = 0.1, grid: int = 100):
        self.pity3, self.tw, self.grid = pity3, today_weight, grid
        self._planners: dict[int, Planner] = {}

    def table(self, balls: int) -> dict[str, list[float]]:
        t = {k: _pity_per_ball(v, balls) for k, v in self.pity3.items()}
        t["Black"] = [1 - (20 / 38) ** balls]
        return t

    def planner(self, balls: int) -> Planner:
        if balls not in self._planners:
            self._planners[balls] = Planner(allin_only=True, grid=self.grid, today_weight=self.tw,
                                            pity=self.table(balls))
        return self._planners[balls]

    def outcome(self, rng: random.Random, label: str, balls: int, death: int, k: int) -> int:
        """Hits of one spin on `label` (-1: Death Pocket)."""
        pl = self.planner(balls)
        p = pl.win_rate(label, k)
        dist = calibrated_dist(p, balls, death) if p is not None else outcome_dist(BY_LABEL[label], balls, death)
        r, acc = rng.random(), 0.0
        for q, h in dist:
            acc += q
            if r < acc:
                return h
        return dist[-1][1]


def draw_cards(rng: random.Random) -> list[str]:
    names, weights = list(OFFER_SEEN), list(OFFER_SEEN.values())
    out: list[str] = []
    while len(out) < 3:
        c = rng.choices(names, weights)[0]
        if c not in out:
            out.append(c)
    return out


@dataclass
class Run:
    cash: float = 25.0
    tokens: int = 4
    paid: float = 100.0
    level: int = 1
    balls: int = 1
    slots: int = 3
    streak: int = 0
    insurance: bool = True
    late: bool = False
    longer: int = 0
    ff: int = 0
    golden: bool = False
    stats: dict = field(default_factory=lambda: {"levels_offer": 0, "rerolls": 0, "balls_bought": 0,
                                                 "level_ups": 0, "reward": 0})


def play(rng: random.Random, pol: TokenPolicy, rates: Rates) -> tuple[int, Run, dict[int, int]]:  # noqa: C901
    r = Run()
    tray_cash, tray_tok = 0.0, 0
    stake: tuple[str, float] | None = None  # the one spot on the table
    level_by_day: dict[int, int] = {}
    day = 1
    while day in TARGETS:
        total = TARGETS[day]
        spins = 3 + r.longer - r.ff
        leveled, charge, offered = False, 1, day < 2
        while True:
            r.cash += tray_cash
            r.tokens += tray_tok
            tray_cash, tray_tok = 0.0, 0
            if not offered:  # the phone rings once a day from day 2 (the agent takes it at the first turn)
                offered = True
                spins += _offer(rng, pol, r)
            leveled = _spend(rng, pol, r, leveled)
            cap = 250.0 * 2 ** (r.level - 1)
            owed = total - r.paid
            w = r.cash + (stake[1] if stake else 0.0)
            bonus = {k: (1.0, 1.0) for k in OUTSIDE} if r.golden else None
            if spins == 0 or (pol.secure_first and pol.secure_from <= day <= pol.secure_until and w >= owed):
                if w >= owed:
                    r.cash, stake, r.paid = w - owed, None, total
                    break
                if r.insurance:
                    r.insurance, spins = False, 2
                    continue
                return day - 1, r, level_by_day
            nxt = TARGETS.get(day + 1, total * 7.5)
            death = 1 if day >= 5 else 0
            today = Day(owed, spins, r.balls, cap, 0.1 * r.paid, death, total / 12, r.late, r.streak, bonus)
            tomorrow = Day(max(nxt - total, 1), 3 + r.longer - r.ff, r.balls, cap * 2, 0.1 * total,
                           1 if day >= 4 else 0, nxt / 12, r.late, bonus=bonus)
            a = rates.planner(r.balls).decide(w, today, tomorrow)
            kind, label = a.kind, (a.option.label if a.option else None)
            if kind == "secure":
                r.cash, stake, r.paid = w - owed, None, total
                break
            if kind == "squeeze":
                pay = owed - total / 12
                r.cash, stake = w - pay, None
                r.paid += pay
                kind = "skip"
            if kind == "stuck":
                spins = 0
                continue
            # place: All In on `label`, or one chip ("skip": Black, "chip": straight 31)
            r.cash, stake = w, None
            if kind == "bet" and label:
                s = min(r.cash, today.cap_at(spins))
            else:
                label, s = ("31 Straight" if kind == "chip" else "Black"), min(1.0, r.cash)
            if s < 1:
                spins = 0
                continue
            r.cash -= s
            h = rates.outcome(rng, label, r.balls, death, r.streak)
            if h <= 0 and charge and kind == "bet":  # Relaunch the lost spot (one charge a day)
                charge = 0
                h = rates.outcome(rng, label, r.balls, death, r.streak)
            if h > 0:
                m = today.mult(BY_LABEL[label])
                r.cash += s + s * m * h * hit_bonus(h)  # the stake stays on the table: counted back into cash
                r.streak = 0
            else:
                r.streak += 1
            spins -= 1
            tray_cash += 0.1 * r.paid
            tray_tok += 1
        reward = 3 * spins if spins > 0 else 1
        tray_tok += reward
        r.stats["reward"] += reward
        level_by_day[day] = r.level
        r.level += r.ff  # Fast Forward: +1 level at each day end
        day += 1
    return day - 1, r, level_by_day


def _offer(rng: random.Random, pol: TokenPolicy, r: Run) -> int:
    """Take the phone offer (with rerolls); returns extra spins for today."""
    vals = pol.offer_values
    cards = draw_cards(rng)
    rerolls = 0
    while True:
        best = max(cards, key=lambda c: vals.get(c, -1))
        bv = vals.get(best, -1)
        need = r.level if pol.reserve else 0
        if (pol.reroll_below is not None and bv < pol.reroll_below and rerolls < pol.max_rerolls
                and r.tokens - REROLL_COST >= need):
            r.tokens -= REROLL_COST
            rerolls += 1
            r.stats["rerolls"] += 1
            cards = draw_cards(rng)
            continue
        break
    if bv <= 0:
        return 0
    if best == "INVESTMENT":
        r.level += 2
        r.cash *= 0.5
        r.stats["levels_offer"] += 2
    elif best == "PILE UP":
        r.level += 1
        r.stats["levels_offer"] += 1
    elif best == "LATE GAME PLAYER":
        r.late = True
    elif best == "LONGER LIFE":
        r.longer += 1
        return 1
    elif best == "FAST FORWARD":
        r.ff += 1
        return -1
    elif best == "SMALL COLLECTION":
        r.slots += 1
    elif best == "COLLECTOR":
        r.slots += 2
    elif best == "QUICK TIP":
        r.tokens += 4
    elif best == "GOLDEN EGG":
        r.golden = True
    elif best == "BORROWED TIME":
        return 2
    return 0


def _spend(rng: random.Random, pol: TokenPolicy, r: Run, leveled: bool) -> bool:
    """Buy balls and the day's Level Up in the policy's order; returns whether today's Level Up is done."""
    done = [leveled]

    def level_up() -> None:
        if not done[0] and r.tokens >= r.level:
            r.tokens -= r.level
            r.level += 1
            r.stats["level_ups"] += 1
            done[0] = True

    def balls() -> None:
        while r.balls < min(r.slots, pol.max_balls) and r.tokens >= 2 and rng.random() < 0.8:
            price = rng.choice((2, 3))
            keep = r.level if pol.reserve else 0  # the next Level Up (today's, or tomorrow's once done) costs `level`
            if r.tokens - price < keep or r.tokens < price:
                break
            r.tokens -= price
            r.balls += 1
            r.stats["balls_bought"] += 1

    if pol.balls_first:
        balls()
        level_up()
    else:
        level_up()
        balls()
    return done[0]


# --- experiment -------------------------------------------------------------------------------------------------
POLICIES = {
    "current": TokenPolicy("current"),
    "levels": TokenPolicy("levels", balls_first=False),
    "levels+reserve": TokenPolicy("levels+reserve", balls_first=False, reserve=True),
    "levels+offers": TokenPolicy("levels+offers", balls_first=False, offer_values=LEVEL_VALUES),
    "levels+reserve+offers": TokenPolicy("levels+reserve+offers", balls_first=False, reserve=True,
                                         offer_values=LEVEL_VALUES),
    "l+r+o+reroll": TokenPolicy("l+r+o+reroll", balls_first=False, reserve=True, offer_values=LEVEL_VALUES,
                                reroll_below=55),
    "l+r+o+reroll2": TokenPolicy("l+r+o+reroll2", balls_first=False, reserve=True, offer_values=LEVEL_VALUES,
                                 reroll_below=85, max_rerolls=2),
    "l+o+secure": TokenPolicy("l+o+secure", balls_first=False, offer_values=LEVEL_VALUES, secure_first=True),
    "l+r+o+secure": TokenPolicy("l+r+o+secure", balls_first=False, reserve=True, offer_values=LEVEL_VALUES,
                                secure_first=True),
    "l+o+3balls": TokenPolicy("l+o+3balls", balls_first=False, offer_values=LEVEL_VALUES, max_balls=3),
    **{f"l+o+secure@{d}": TokenPolicy(f"l+o+secure@{d}", balls_first=False, offer_values=LEVEL_VALUES,
                                       secure_first=True, secure_from=d) for d in (3, 4, 5, 6, 7, 8)},
    **{f"l+o+secure..{d}": TokenPolicy(f"l+o+secure..{d}", balls_first=False, offer_values=LEVEL_VALUES,
                                        secure_first=True, secure_until=d) for d in (3, 5, 7)},
}

_RATES: Rates | None = None


def _init(pity3: dict, tw: float, grid: int) -> None:
    global _RATES
    _RATES = Rates(pity3, tw, grid)


def _one(args: tuple[str, int]) -> tuple[str, int, int, dict, dict]:
    name, seed = args
    rng = random.Random(seed)
    days, r, lv = play(rng, POLICIES[name], _RATES)
    return name, seed, days, r.stats, lv


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=300)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--policies", default=",".join(POLICIES))
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--grid", type=int, default=100)
    a = ap.parse_args()
    from tyg.play.agent import load_pity

    pity3 = load_pity()
    names = [n.strip() for n in a.policies.split(",") if n.strip()]
    jobs = [(n, a.seed + i) for n in names for i in range(a.runs)]  # same seeds for every policy
    with Pool(a.jobs, initializer=_init, initargs=(pity3, 0.1, a.grid)) as pool:
        res = pool.map(_one, jobs, chunksize=4)
    print(f"{a.runs} runs per policy, seeds {a.seed}..{a.seed + a.runs - 1}; pity per 3 balls: "
          f"{ {k: [round(x, 2) for x in v] for k, v in pity3.items()} }")
    print(f"{'policy':24s} mean  sd/sqrtN  clear>=7  >=8    >=9    =10   lvl@d7  lv-ups offerLv balls rerolls reward")
    for n in names:
        rs = [x for x in res if x[0] == n]
        d = [x[2] for x in rs]
        se = statistics.pstdev(d) / len(d) ** 0.5
        lv7 = [x[4].get(7) for x in rs if 7 in x[4]]

        def avg(key: str, rs: list = rs) -> float:
            return statistics.mean(x[3][key] for x in rs)

        print(f"{n:24s} {statistics.mean(d):5.2f} {se:6.2f}   "
              + "  ".join(f"{sum(v >= t for v in d) / len(d):5.1%}" for t in (7, 8, 9, 10))
              + f"  {statistics.mean(lv7) if lv7 else 0:6.1f}  {avg('level_ups'):6.1f} {avg('levels_offer'):6.2f}"
                f" {avg('balls_bought'):5.1f} {avg('rerolls'):6.2f} {avg('reward'):6.1f}")


if __name__ == "__main__":
    main()
