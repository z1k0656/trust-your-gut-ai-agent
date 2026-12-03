"""Run state the agent tracks between screens (PLAN.md v4 §7 working + run memory, Phase 4 subset).

Numbers that the screen shows directly (cash, tokens) are read every time from the HUD and never stored as truth.
Numbers the agent cannot read yet (target paid, Bet Limit level, stakes on the table, spins used) are tracked from
its own verified actions and saved to `state.json` after every change, so a stopped run can be resumed. Constants
come from docs/FACTS.md (V29, V32, V45, V46).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

# FACTS V29/V45: day targets (paid amount carries over between days).
TARGETS = {1: 200, 2: 500, 3: 2_000, 4: 8_000, 5: 30_000, 6: 150_000, 7: 500_000, 8: 2_000_000,
           9: 10_000_000, 10: 75_000_000}  # days 9-10: runs 20-21 panel "2M / 10M", "10M / 75M"
# Day 10 also showed "10M / 50M" (run 36, V80): 75M stays the fallback (the larger one) until the panel is read.
LAST_DAY = 10  # campaign end: clearing day 10 opens the elevator (Endless) / stairs (V80)
SPINS_PER_DAY = 3  # V11, V22 (items such as Health Insurance can add spins)


ENDLESS_GROWTH = 36  # day 11 300M -> day 12 10.8B (run41 panel); later days ASSUMED alike until read


def target_for(day: int) -> int | None:
    """The day's base target; Endless days (11+) from the measured start and growth (the panel overrides)."""
    if day > LAST_DAY:
        return int(300_000_000 * ENDLESS_GROWTH ** (day - 11))
    return TARGETS.get(day)


def bet_cap(level: int) -> int:
    """FACTS V32/V46: Lv1 250, doubling per level."""
    return 250 * 2 ** (level - 1)


def level_up_cost(level: int) -> int:
    """Tokens to go from `level` to level+1 (V32/V46: 1, 2, 3, 4, 5, 6...; doubled by Jewelry Box, not modelled)."""
    return level


@dataclass
class RunState:
    day: int = 1
    target_paid: int = 100          # day 1 starts at 100/200 (V22)
    bet_level: int = 1
    spins_used: int = 0             # spins pulled today
    leveled_today: bool = False     # one Bet Limit upgrade per day (V32)
    stakes: dict[str, int] = field(default_factory=dict)  # spot label -> stake the agent believes is on it
    target_total_override: int | None = None  # for days beyond the known table
    cashback_at: list[int] | None = None  # [day, spins_used] when the tray was last emptied
    balls: int = 1                  # balls in the Ball Slots (a new run starts with 1 of 3, V10)
    ball_slots: int = 3             # offers can add slots (Small Collection +1, Collector +2)
    death_pockets: int = 0          # the Death Pocket choice after the day-4 Showdown adds one (V37)
    offer_day: int = 0              # day on which the microphone was answered (or given up)
    mic_tries: int = 0              # microphone attempts today
    offers_taken: list[str] = field(default_factory=list)
    loss_streak: int = 0  # consecutive lost spins (pity, FACTS V72); carries over to the next day
    market_tried: list[str] = field(default_factory=list)  # Market baskets tried today
    no_remove_day: int | None = None  # day on which All Out did nothing (Showdown "You cannot remove placed bets")
    mementos: list[str] = field(default_factory=list)  # owned Mementos (names as in knowledge/items.json)
    memento_slots: int = 5          # rack slots (V10); Red Phone / Trash Can add, Ball Collection removes
    shop_day: int = 0               # day on which the Memento cages were surveyed
    win_streak: int = 0             # consecutive won spins (Boxing Gloves)
    played_last: list[str] = field(default_factory=list)  # spots staked on the last spin
    lock_day: int | None = None     # day with Showdown "bet spots played on the previous spin become locked" (V69)
    campaign_won: bool = False      # day 10 cleared: the run is over; the agent does not act on it again
    vent_kicked: bool = False       # the vent was kicked this run (once: a second kick shut the grille over the tool)
    vent_tool: str | None = None    # tool lying in the vent: "SAW", ... ("EMPTY": none; None: not looked yet)
    tools_used: list[str] = field(default_factory=list)
    insurance_used: bool = False    # Health Insurance's +2 spins happened (once per run, V44)
    blocked: list[str] = field(default_factory=list)  # bet spots that would not hover today (covered)
    blocked_day: int | None = None
    pending_choice: str | None = None  # an item whose screen comes next (Venom Drink: choose a pocket)
    ball_names: list[str] = field(default_factory=list)  # balls bought (the start ball is a DEFAULT BALL)
    level_adj: int = 0              # Bet Limit levels the measured cap differs by today (All In check)
    level_adj_day: int | None = None
    spot_day: int = 0             # day on which the position on the table spot was last checked

    @property
    def blocked_today(self) -> list[str]:
        return self.blocked if self.blocked_day == self.day else []

    @property
    def locked_spots(self) -> set[str]:
        """Spots the agent cannot bet on now: on a lock day, the ones played on the previous spin (V69), and spots
        whose hover point something covers today (blocked)."""
        locked = set(self.played_last) if self.lock_day == self.day else set()
        return locked | set(self.blocked_today)

    @property
    def stakes_locked(self) -> bool:
        return self.no_remove_day == self.day

    @property
    def target_total(self) -> int | None:
        return self.target_total_override or target_for(self.day)

    @property
    def remaining(self) -> int | None:
        t = self.target_total
        return None if t is None else max(t - self.target_paid, 0)

    @property
    def cap(self) -> int:
        adj = self.level_adj if self.level_adj_day == self.day else 0
        return bet_cap(self.bet_level + self.raven_levels + adj)

    @property
    def raven_levels(self) -> int:
        """Raven Skull: "+1 Bet Limit level for each Death Pocket on the roulette" (ASSUMED until the cap check in
        Agent._all_in confirms it: docs/ENDLESS_PLAN.md 4.3)."""
        return self.death_pockets if "RAVEN SKULL" in self.mementos else 0

    @property
    def late_game(self) -> bool:
        return "LATE GAME PLAYER" in self.offers_taken

    @property
    def cap_now(self) -> int:
        """Bet Limit for the coming spin: Late Game Player gives x8 on the last spin and x0.5 before (V41, V67)."""
        if not self.late_game:
            return self.cap
        return self.cap * 8 if self.spins_left <= 1 else self.cap // 2

    @property
    def mementos_in_slots(self) -> int:
        from tyg.decision.mementos import ON_BUY, OnBuy

        return sum(1 for m in self.mementos if ON_BUY.get(m, OnBuy()).takes_slot)

    @property
    def staked(self) -> int:
        return sum(self.stakes.values())

    @property
    def spins_left(self) -> int:
        return max(self.day_spins - self.spins_used, 0)

    @property
    def day_spins(self) -> int:
        """Spins a day starts with: Longer Life +1, Fast Forward -1 (offers, V41/V68), Double Watch +1 (V74)."""
        return (SPINS_PER_DAY + ("LONGER LIFE" in self.offers_taken) - ("FAST FORWARD" in self.offers_taken)
                + ("DOUBLE WATCH" in self.mementos))

    def new_day(self) -> None:
        self.day += 1
        if "FAST FORWARD" in self.offers_taken:  # +1 Bet Limit level whenever a day ends (card text, V68)
            self.bet_level += 1
        self.spins_used = 0
        self.mic_tries = 0
        self.leveled_today = False
        self.target_total_override = None
        self.market_tried = []  # the Market restocks every day (V35)

    # --- persistence ----------------------------------------------------------------------------------------
    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=1))
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> RunState:
        return cls(**json.loads(path.read_text()))
