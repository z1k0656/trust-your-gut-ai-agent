"""Endless build simulator (docs/ENDLESS_PLAN.md 4.3): can a build follow the Endless targets, and for how long?

usage (dev venv): python -m sim.endless_sim [--runs 2000] [--growth 36] [--builds a,b] [--start-cash 1.5]

Each run starts at day 11 with a finished build (items owned, balls in slots), the Bet Limit level and tokens of a
typical won campaign (run41: level 14, ~6 tokens, cash ~1.5x the day-11 target) and plays Endless days until a
target is missed. Every ball is simulated: where it lands (38 pockets, real colours; pity +15 pp per lost spin on
the Highest Bet's pockets, FACTS V72), what its effect does (copies, counts, bonuses), and the payout by the fitted
formula (FACTS V91): mult = ((base + spot bonuses) x ball factor + Highest-Bet bonuses) x (x-items) x 1.25^Sleeping.

ASSUMED (to be measured): Endless targets after day 12 (x`growth` a day; day 11 300M, day 12 10.8B measured), x1.5
on Showdown days (13, 16, ...), copies' rules from the COLLECTION texts (Odd Ball copies are kept and go to a free
slot, else the Reserve; the Reserve launches only with a charged Slingshot), Eye Bell doubles ball effects.
"""

from __future__ import annotations

import argparse
import random
import statistics
from dataclasses import dataclass, field

# --- the wheel -------------------------------------------------------------------------------------------------
BLACK = {2, 4, 6, 8, 10, 11, 13, 15, 17, 20, 22, 24, 26, 28, 29, 31, 33, 35}
POCKETS = list(range(1, 37)) + [0, 37]  # 37 = 00
BASE = {"31 Straight": 35.0, "Black": 1.0}
MUSHROOMS = "double"  # Suspicious Mushrooms per DP landing: "double" (x2 each) or "linear" (+2 to the factor each)
SPOT_POCKETS = {"31 Straight": {31}, "Black": BLACK}


def is_black(p: int) -> bool:
    return p in BLACK


def is_odd(p: int) -> bool:
    return 1 <= p <= 36 and p % 2 == 1


# --- builds --------------------------------------------------------------------------------------------------------
@dataclass
class Build:
    name: str
    spot: str
    balls: list[str]                  # balls in the slots at the start of day 11
    mementos: list[str] = field(default_factory=list)
    slots: int = 5                    # ball slots
    level_bonus: int = 0              # Bet Limit levels from items (Red Phone +1, Road Cone -3, ...)
    note: str = ""
    dp_start: int = 1                 # Death Pockets on the wheel at day 11 (the day-4 Showdown adds one, V37)
    dp_per_day: int = 0               # Venom Drinks bought per Endless day (each: a chosen pocket -> Death Pocket)


BUILDS = {
    "current": Build("current", "31 Straight", ["DEFAULT BALL"] * 4, ["MOUSE TRAP", "EMPTY FRAME"], 4,
                     note="run41-like: what the agent buys today"),
    "black_stack": Build("black_stack", "Black",
                         ["SPIKY BALL", "SPIKY BALL", "BLACKBERRY BALL", "MUSHROOM BALL", "LIZARD EYE BALL"],
                         ["SEALED CONTRACT", "EMPTY FRAME", "MOUSE TRAP"], 5,
                         note="Black every spin, +2/+1 per black landing, copies on black"),
    "wire_black": Build("wire_black", "Black", ["WIRE BALL"] * 4 + ["MUSHROOM BALL"],
                        ["SEALED CONTRACT", "EMPTY FRAME", "MOUSE TRAP", "EYE BELL"], 5,
                        note="Wire +1 per landing on the Highest Bet, Eye Bell doubles"),
    "odd_storm": Build("odd_storm", "Black", ["ODD BALL"] * 3 + ["WIRE BALL"] * 2,
                       ["SLINGSHOT", "EYE BELL", "EMPTY FRAME", "JAR OF MARBLES"], 10,
                       note="Odd Ball copies itself on Odd (kept); Slingshot launches the Reserve"),
    "odd_storm_noeye": Build("odd_storm_noeye", "Black", ["ODD BALL"] * 3 + ["WIRE BALL"] * 2,
                             ["SLINGSHOT", "EMPTY FRAME", "JAR OF MARBLES"], 10, note="odd_storm without Eye Bell"),
    "death_engine": Build("death_engine", "31 Straight", ["POISON BALL"] * 2 + ["DEFAULT BALL"] * 3,
                          ["RAVEN SKULL", "SUSPICIOUS MUSHROOMS", "BIKER HELMET", "MOUSE TRAP", "CURSED BOOK"], 5,
                          dp_start=6, dp_per_day=2,
                          note="Raven Skull +1 level per Death Pocket, Mushrooms x2 per DP landing today, "
                               "Biker Helmet keeps 31 alive, Poison counts DPs, 2 Venom Drinks a day"),
    "death_engine_max": Build("death_engine_max", "31 Straight", ["POISON BALL"] * 3 + ["DEFAULT BALL"] * 2,
                              ["RAVEN SKULL", "SUSPICIOUS MUSHROOMS", "BIKER HELMET", "MOUSE TRAP"], 5,
                              dp_start=10, dp_per_day=3, note="10 Death Pockets at day 11, +3 a day, 3 Poison Balls"),
    "death_no_raven": Build("death_no_raven", "31 Straight", ["POISON BALL"] * 3 + ["DEFAULT BALL"] * 2,
                            ["SUSPICIOUS MUSHROOMS", "BIKER HELMET", "MOUSE TRAP"], 5, dp_start=10, dp_per_day=3,
                            note="death_engine_max without Raven Skull (no cap growth from Death Pockets)"),
    "death_no_poison": Build("death_no_poison", "31 Straight", ["DEFAULT BALL"] * 5,
                             ["RAVEN SKULL", "SUSPICIOUS MUSHROOMS", "BIKER HELMET", "MOUSE TRAP"], 5,
                             dp_start=10, dp_per_day=3, note="death_engine_max with plain balls"),
    "death_engine_slow": Build("death_engine_slow", "31 Straight", ["POISON BALL"] * 2 + ["DEFAULT BALL"] * 3,
                               ["RAVEN SKULL", "SUSPICIOUS MUSHROOMS", "BIKER HELMET", "MOUSE TRAP"], 5,
                               dp_start=3, dp_per_day=1, note="fewer Death Pockets: 3 at day 11, +1 a day"),
    "death_no_helmet": Build("death_no_helmet", "31 Straight", ["POISON BALL"] * 2 + ["DEFAULT BALL"] * 3,
                             ["RAVEN SKULL", "SUSPICIOUS MUSHROOMS", "MOUSE TRAP"], 5, dp_start=6, dp_per_day=2,
                             note="death_engine without Biker Helmet: a DP landing kills the bet"),
    "x_product": Build("x_product", "Black", ["DEFAULT BALL"] * 3 + ["SLEEPING BALL"] * 2,
                       ["ROAD CONE", "EMPTY FRAME", "MOUSE TRAP", "SEALED CONTRACT"], 5, level_bonus=-3,
                       note="static multipliers: Road Cone x3 (-3 levels), Empty Frame x2, Sleeping x1.25 each"),
}


# --- one Endless run -------------------------------------------------------------------------------------------
@dataclass
class Config:
    growth: float = 36.0       # target ratio per Endless day after day 12 (day 11 -> 12 measured: 36)
    day11: float = 300e6       # base day-11 target (run36 panel)
    showdown: float = 1.5      # target factor on Showdown days (every 3rd day: 13, 16, ...)
    start_cash: float = 1.5    # cash at day 11 in multiples of its target (run41: 232M + 75M paid vs 300M)
    level: int = 14            # Bet Limit level at day 11 (run41)
    tokens: int = 6
    spins: int = 4             # spins a day (run41 had 4: Longer Life)
    max_days: int = 25
    ball_cap: int = 20000      # simulation guard (huge numbers mean "it explodes")


def target(day: int, c: Config) -> float:
    if day == 11:
        return c.day11
    t = c.day11 * c.growth ** (day - 11)
    return t * (c.showdown if day % 3 == 1 else 1.0)  # day 13, 16, 19 ... (Showdowns on 4, 7, 10 in the campaign)


def land(rng: random.Random, spot: set[int], streak: int) -> int:
    """A ball's pocket: the Highest Bet's pockets get +15 pp per lost spin (V72), the rest share what is left."""
    p_spot = min(len(spot) / 38 + 0.15 * streak, 0.99)
    if rng.random() < p_spot:
        return rng.choice(sorted(spot))
    return rng.choice([p for p in POCKETS if p not in spot])


@dataclass
class SpinResult:
    hits: int
    spot_add: float
    hb_add: float
    gained: list[str]
    dp_landings: int = 0
    killed: bool = False


def death_pockets(rng: random.Random, n: int, b: Build) -> set[int]:
    """Chosen pockets (Venom Drink) away from the bet and from the 3rd Dozen that Biker Helmet relies on."""
    keep = SPOT_POCKETS[b.spot] | set(range(25, 37))
    free = [p for p in POCKETS if p not in keep]
    return set(rng.sample(free, min(n, len(free))))


def spin(rng: random.Random, b: Build, slots: list[str], reserve: list[str], slingshot: bool, streak: int,
         blackberry: int, dps: set[int] = frozenset()) -> SpinResult:
    spot = SPOT_POCKETS[b.spot]
    eye = 2 if "EYE BELL" in b.mementos else 1
    launched = [x for x in slots if x != "SLEEPING BALL"] + (reserve if slingshot else [])
    hits = 0
    spot_add = 0.0
    gained: list[str] = []
    first_black = None
    dp_land = 0
    queue = list(launched)
    copies_left = {"MUSHROOM BALL": 3}
    i = 0
    while i < len(queue) and i < 50000:
        ball = queue[i]
        i += 1
        p = land(rng, spot, streak)
        if i == 1 and "SEALED CONTRACT" in b.mementos and len(launched) >= 3:
            p = rng.choice(sorted(BLACK & spot)) if spot & BLACK else rng.choice(sorted(BLACK))
        if ball == "LIZARD EYE BALL" and first_black is not None and is_black(p) != first_black:
            p = rng.choice(sorted(BLACK if first_black else set(range(1, 37)) - BLACK))
        if first_black is None:
            first_black = is_black(p)
        if p in dps:
            dp_land += 1
        on = p in spot
        if on:
            hits += 3 if (ball == "EVIL EYE BALL" and b.spot == "31 Straight") else 2 if ball == "HEAVY BALL" else 1
            if ball == "POISON BALL":
                hits += len(dps)  # counts as +1 landed ball for every Death Pocket on the roulette
        for _ in range(eye):
            if ball == "SPIKY BALL" and is_black(p) and b.spot == "Black":
                spot_add += 2
            if ball == "WIRE BALL" and on:
                spot_add += 1
            if ball == "BLACKBERRY BALL" and is_black(p):
                gained.append("+BLACKBERRY")
            if ball == "MUSHROOM BALL" and is_black(p) and copies_left["MUSHROOM BALL"] > 0:
                copies_left["MUSHROOM BALL"] -= 1
                queue.append("MUSHROOM BALL")
            if ball == "YIN YANG BALL" and i <= len(launched):
                queue.append("YIN YANG BALL")
            if ball == "ODD BALL" and is_odd(p):
                gained.append("ODD BALL")
    if b.spot == "Black":
        spot_add += blackberry
    hb_add = 5.0 if "MOUSE TRAP" in b.mementos else 0.0
    # A ball in a Death Pocket removes the bets (V48), unless Biker Helmet covers an inside bet in the played dozen
    killed = dp_land > 0 and not ("BIKER HELMET" in b.mementos and b.spot == "31 Straight")
    return SpinResult(hits, spot_add, hb_add, gained, dp_land, killed)


def mult(b: Build, r: SpinResult, slots: list[str], last_spin: bool, susp: int = 0) -> float:
    if r.hits <= 0 or r.killed:
        return 0.0
    # "x2 Multiplier to all spots per landed ball in a Death Pocket, for today (current x1.0)": doubling per landing,
    # or +2 to the factor per landing like other "(current x1.0)" items (Fireworks, Silent Mask)? MUSHROOMS selects.
    if "SUSPICIOUS MUSHROOMS" in b.mementos:
        x = 2.0 ** susp if MUSHROOMS == "double" else 1.0 + 2.0 * susp
    else:
        x = 1.0
    if "EMPTY FRAME" in b.mementos and b.spot == "Black":
        x *= 2
    if "ROAD CONE" in b.mementos:
        x *= 3
    if "TOY ROCKET" in b.mementos and b.spot != "Black" and last_spin:
        x *= 2
    sleep = 1.0 + 0.25 * slots.count("SLEEPING BALL")
    bf = 1.0 + 0.5 * (r.hits - 1)
    return ((BASE[b.spot] + r.spot_add) * bf + r.hb_add) * x * sleep


def play(rng: random.Random, b: Build, c: Config) -> tuple[int, list[float]]:
    """Days cleared in Endless (day 11 = 1) and the best payout multiplier seen each day."""
    level = c.level + b.level_bonus
    tokens = c.tokens
    cash = c.start_cash * target(11, c)
    slots = list(b.balls)
    reserve: list[str] = []
    blackberry = 0
    streak = 0
    sling_charge = 0
    best: list[float] = []
    n_dp = b.dp_start
    typical = BASE[b.spot]  # running estimate of a winning spin's multiplier (for stake sizing)
    recent: list[float] = []
    for day in range(11, 11 + c.max_days):
        owed = target(day, c)
        day_best = 0.0
        if tokens >= level:  # one Level Up a day, costs the level (V32)
            tokens -= level
            level += 1
        if day > 11:
            n_dp += b.dp_per_day  # Venom Drinks bought this morning (+5 tokens each)
            tokens += 5 * b.dp_per_day
        dps = death_pockets(rng, n_dp, b) if n_dp else set()
        raven = len(dps) if "RAVEN SKULL" in b.mementos else 0  # +1 Bet Limit level per Death Pocket
        cap = 250 * 2 ** (level + raven - 1)
        susp = 0
        paid_day = False
        for s in range(c.spins):
            if cash >= owed:
                tokens += 3 * (c.spins - s)
                cash -= owed
                paid_day = True
                break
            # Bet what the day still needs at a typical win (x1.5 margin), not everything: a lost all-in at a huge
            # cap (Raven Skull) wipes the run. The last spin of the day goes all in (nothing to keep it for).
            # Spread the cash over the spins left (a huge Raven Skull cap otherwise puts it all on the first spin).
            need = (owed - cash) / max(typical, 1.0) * 1.5
            left = c.spins - s
            stake = min(cap, cash) if left == 1 else min(cap, cash / left, max(need, 1.0))
            if stake < 1:
                break
            sling_charge += 1
            sling = "SLINGSHOT" in b.mementos and sling_charge >= 5
            if sling:
                sling_charge = 0
            r = spin(rng, b, slots, reserve, sling, streak, blackberry, dps)
            tokens += 1
            susp += r.dp_landings
            blackberry += sum(g == "+BLACKBERRY" for g in r.gained)
            for g in r.gained:
                if g == "ODD BALL" and len(slots) + len(reserve) < c.ball_cap:
                    (slots if len(slots) < b.slots else reserve).append("ODD BALL")
            m = mult(b, r, slots, s == c.spins - 1, susp)
            day_best = max(day_best, m)
            if m > 0:
                recent = (recent + [m])[-3:]
                typical = min(recent)  # cautious: one huge win must not shrink the next stakes
                cash += stake * m
                streak = 0
            else:
                cash -= stake
                streak += 1
        if not paid_day and cash >= owed:
            cash -= owed
            tokens += 1
            paid_day = True
        best.append(day_best)
        if not paid_day:
            return day - 11, best
    return c.max_days, best


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--growth", type=float, default=36.0)
    ap.add_argument("--start-cash", type=float, default=1.5)
    ap.add_argument("--spins", type=int, default=4)
    ap.add_argument("--builds", default=",".join(BUILDS))
    ap.add_argument("--mushrooms", choices=["double", "linear"], default="double")
    a = ap.parse_args()
    global MUSHROOMS
    MUSHROOMS = a.mushrooms
    print(f"Suspicious Mushrooms: {MUSHROOMS}")
    c = Config(growth=a.growth, start_cash=a.start_cash, spins=a.spins)
    print(f"{a.runs} runs per build, seeds {a.seed}..; Endless target x{c.growth}/day after day 12, "
          f"start cash {c.start_cash}x the day-11 target, level {c.level}, {c.spins} spins/day")
    print(f"{'build':18s} {'mean':>6s} {'d11':>6s} {'d12':>6s} {'d13':>6s} {'d14':>6s} {'d15+':>6s}  "
          f"{'best mult d11/d12/d13 (median)':>32s}")
    for name in a.builds.split(","):
        b = BUILDS[name]
        days, bests = [], [[], [], []]
        for i in range(a.runs):
            d, best = play(random.Random(a.seed + i), b, c)
            days.append(d)
            for k in range(3):
                if k < len(best):
                    bests[k].append(best[k])
        pct = [100 * sum(d >= k for d in days) / len(days) for k in (1, 2, 3, 4, 5)]
        med = "/".join(f"{statistics.median(x):.0f}" if x else "-" for x in bests)
        print(f"{name:18s} {statistics.mean(days):6.2f} " + " ".join(f"{p:5.1f}%" for p in pct) + f"  {med:>32s}")
        print(f"{'':18s} {b.note}")
    need = [target(d, c) / (250 * 2 ** (c.level + d - 12)) / c.spins for d in (11, 12, 13, 14)]
    print("multiplier needed per spin (target / cap / spins), days 11-14: "
          + ", ".join(f"{n:,.0f}" for n in need))


if __name__ == "__main__":
    main()
