"""Mementos for the agent's way of betting (step 2, 2026-12-02): what an owned Memento does to a bet, what it does
once when bought, and how much one in the Market is worth to us.

Effects come from the in-game COLLECTION texts (knowledge/items.json, FACTS V74). Only Mementos that matter for the
agent's play are modelled: it plays ONE spot per spin (so that spot is the Highest Bet), either straight 31
(inside) or Black / 3rd Dozen (outside). A Memento's "+N Multiplier" adds to the spot's multiplier (Red shows
"Mult 1.0", a straight "Mult 35.0", FACTS V19), "XN" multiplies it; '+' effects are assumed to resolve before 'x'
ones (Mementos resolve left to right; the agent does not reorder its rack yet, so this is optimistic for x-items).
Averages are used for random or recharging effects. Everything not listed is worth 0 and changes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

INSIDE = {"31 Straight", "31 34 Split", "31 32 34 35 Corner", "31 - 36 Six Line"}
OUTSIDE = {"Black", "3rd Dozen"}
PRICE = {"Common": 2, "Rare": 3, "Epic": 5, "Legendary": 7}  # Market tokens by rarity (guide; Market shots agree)
MEMENTO_SLOTS = 5                                             # the rack starts with 5 slots (V10)


@dataclass
class Ctx:
    """What the bonus of an owned Memento depends on."""
    tokens: int = 0
    memento_slots: int = MEMENTO_SLOTS
    mementos: int = 0              # Mementos taking a slot
    ball_slots: int = 3
    balls: int = 1
    last_spin: bool = False        # the last spin of the day
    win_streak: int = 0            # consecutive wins of the Highest Bet (Boxing Gloves)
    death_pockets: int = 0         # Death Pockets on the wheel (Raven Skull)


def bet_bonus(owned: list[str], label: str, c: Ctx) -> tuple[float, float]:
    """(add, factor) for a one-spot bet on `label`: effective multiplier = (base + add) * factor."""
    add, x = 0.0, 1.0
    inside, outside = label in INSIDE, label in OUTSIDE
    empty_slots = max(c.memento_slots - c.mementos, 0)
    for m in owned:
        if m == "MOUSE TRAP":            # +5 to Highest Bet if only one spot is played
            add += 5
        elif m == "MATCHBOX":            # +2 to Highest Bet per empty Memento slot
            add += 2 * empty_slots
        elif m == "FUZZY DICE":          # random +1..+7 to Highest Bet (Breakable 20 %)
            add += 4
        elif m == "BOXING GLOVES":       # +1 per win of the Highest Bet in a row
            add += c.win_streak
        elif m == "TOY GRAMOPHONE":      # +1 to all spots per 5 tokens owned
            add += c.tokens // 5
        elif m == "CALCULATOR":          # +2 per token for one spin, Recharge 4: about one spin in four
            add += 2 * c.tokens / 4
        elif m == "MP3 PLAYER" and label == "Black":  # +7 to Black for one spin, Recharge 3
            add += 7 / 3
        elif m == "BEACH BUCKET":        # +4 to all spots per empty ball slot
            add += 4 * max(c.ball_slots - c.balls, 0)
        elif m == "RED PEPPERS" and inside:   # +1 to inside bets per Red pocket (18 on an untouched wheel)
            add += 18
        elif m == "OYSTER" and inside:   # +10 to the Highest Inside Bet if no outside bets
            add += 10
        elif m == "EMPTY FRAME" and outside:  # x2 to outside spots if no inside bets
            x *= 2
        elif m == "TOY ROCKET" and inside and c.last_spin:
            x *= 2
        elif m == "ROAD CONE":           # x3 to all spots (bought with -3 Bet Limit levels)
            x *= 3
    return add, x


@dataclass
class OnBuy:
    bet_levels: int = 0
    memento_slots: int = 0
    ball_slots: int = 0
    day_spins: int = 0
    takes_slot: bool = True


ON_BUY = {
    "RED PHONE": OnBuy(bet_levels=1, memento_slots=1),
    "CANNED FISH": OnBuy(bet_levels=2),
    "TRASH CAN": OnBuy(memento_slots=2),
    "GUMBALL MACHINE": OnBuy(ball_slots=1),
    "BALL COLLECTION": OnBuy(ball_slots=2, memento_slots=-1),
    "DOUBLE WATCH": OnBuy(day_spins=1),
    "ROAD CONE": OnBuy(bet_levels=-3),
    "MINI SLOT MACHINE": OnBuy(takes_slot=False),
    "VENOM DRINK": OnBuy(takes_slot=False),
}
REPEATABLE = {"FUZZY DICE", "VENOM DRINK"}  # worth buying again while owned (Venom: one more Death Pocket each)

# Worth to the agent (0 = never buy). Highest first: guaranteed wins and big multipliers on the one spot it plays,
# then Bet Limit / spins / slots, then smaller or conditional bonuses. Never: items that break other Mementos, lock
# the outside bets the agent also uses, or open pocket-choice screens it cannot handle yet.
VALUE = {
    "SEALED CONTRACT": 100,   # first ball always Black with 3+ balls: Black wins every spin (bar a Death Pocket)
    # Endless engine (docs/ENDLESS_PLAN.md 4.3): Raven Skull "+1 Bet Limit level for each Death Pocket on the
    # roulette" is the one piece that grows the stake cap; Venom Drink makes a Death Pocket (+5 tokens, no slot).
    # Bought now to measure them live (the cap check in Agent._all_in).
    "RAVEN SKULL": 92,
    "VENOM DRINK": 85,
    "MOUSE TRAP": 95,
    "MATCHBOX": 90,
    "DOUBLE WATCH": 88,
    "RED PHONE": 85,
    "RED PEPPERS": 80,
    "OYSTER": 75,
    "EMPTY FRAME": 70,
    "TRASH CAN": 60,
    "EXPLOSIVES": 60,         # +1 Relaunch charge
    "GUMBALL MACHINE": 55,
    "TOY GRAMOPHONE": 55,
    "FUZZY DICE": 50,
    "TOY ROCKET": 50,
    "BOXING GLOVES": 45,
    "PURSE": 45,              # cashback +5 %
    "CALCULATOR": 45,
    "MP3 PLAYER": 40,
    "BEACH BUCKET": 30,
    "GLUE": 30,               # losing bets stay on the table
    "BALL COLLECTION": 30,
    "BROKEN PIGGY BANK": 10,
    "MINI SLOT MACHINE": 10,
}
BUY_MIN_VALUE = 40


def is_memento(name: str, knowledge: dict[str, dict]) -> bool:
    return knowledge.get(name, {}).get("kind") == "memento"


def price(name: str, knowledge: dict[str, dict]) -> int:
    return PRICE.get(knowledge.get(name, {}).get("rarity") or "", 99)


def worth(name: str, owned: list[str], c: Ctx) -> int:
    """Value of buying `name` now (0 = do not buy)."""
    v = VALUE.get(name, 0)
    if v <= 0:
        return 0
    if name in owned and name not in REPEATABLE:  # most effects do not stack usefully with a second copy
        return 0
    if name == "VENOM DRINK":  # a Death Pocket only pays with Raven Skull; alone it is just a risk to every spin
        return v if "RAVEN SKULL" in owned else 0
    if name == "RAVEN SKULL" and c.death_pockets == 0:
        return 75  # worth nothing until a Death Pocket exists (day-4 Showdown choice, Venom Drink)
    if name == "SEALED CONTRACT" and c.balls < 3:
        return 60 if c.ball_slots >= 3 else 0  # works only with 3 balls launched: later, once balls are bought
    if name == "MATCHBOX":  # each Memento bought later costs it +2; worth less with a fuller rack
        return v if c.memento_slots - c.mementos >= 3 else 50
    if ON_BUY.get(name, OnBuy()).takes_slot and c.mementos >= c.memento_slots:
        return 0  # no free slot
    return v
