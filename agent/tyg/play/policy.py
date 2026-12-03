"""Scripted baseline policy for the closed loop (PLAN.md v4 Phase 4: "scripted legal agent").

This is NOT the decision engine (that is Phase 6: day DP + belief). It is a simple, explainable rule set that keeps
the number of aimed actions small, so the loop itself can be tested for reliability:

* **Pay** as soon as cash (plus stakes the agent can take back with All Out) covers the rest of today's target.
* **Bet bold** otherwise: put everything (up to the Bet Limit) on one spot, the safest spot whose win would cover
  what is still owed. Spots form a nested ladder around one number (default 31, a heat pocket in run 01), so a
  hit on 31 wins on every rung. Base multipliers from the payout board (FACTS V18, V27); items are ignored.
* **Buy balls** (up to 3 Ball Slots) when tokens allow.
* **Level Up** the Bet Limit when the agent has more money than the limit allows and enough tokens.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tyg.play.state import RunState, level_up_cost

# (multiplier, tooltip title) from safest to boldest; every rung contains 31.
LADDER_31: list[tuple[int, str]] = [
    (1, "Black"),
    (2, "3rd Dozen"),
    (5, "31 - 36 Six Line"),
    (8, "31 32 34 35 Corner"),
    # (17, "31 34 Split") left out: the split line is a thin target, and a chip on it hides it (run10, 2026-12-01)
    (35, "31 Straight"),
]


@dataclass
class BetPlan:
    spot: str | None                     # where to go All In (None: nothing to bet)
    clear: list[str] = field(default_factory=list)  # spots to All Out first (stake moves back to cash)
    reason: str = ""


@dataclass
class Baseline:
    ladder: list[tuple[int, str]] = field(default_factory=lambda: list(LADDER_31))

    def should_level_up(self, s: RunState, cash: int, tokens: int) -> bool:
        """Every day when affordable: the day planner shows the Bet Limit is the main constraint from day 4 on
        (day 5, 20K owed, 5,320 cash: 0.1 % with cap 500 vs 10.8 % with cap 2,000)."""
        return not s.leveled_today and tokens >= level_up_cost(s.bet_level)

    def should_buy_ball(self, s: RunState, tokens: int) -> bool:
        """More balls = more independent hits per spin (V19). Fill the 3 Ball Slots while tokens allow (balls cost
        2-3 tokens, V23); extra balls would only go to the Reserve."""
        return s.balls < s.ball_slots and tokens >= 2

    def pay_plan(self, s: RunState, cash: int) -> tuple[int, list[str]] | None:
        """(amount to pay, spots to clear first) when the remaining target can be paid now, else None."""
        r = s.remaining
        if r is None or r == 0:
            return None
        if cash >= r:
            return r, []
        if not s.stakes_locked and cash + s.staked >= r:
            return r, sorted(k for k, v in s.stakes.items() if v > 0)
        return None

    def bet_plan(self, s: RunState, cash: int) -> BetPlan:
        wealth = cash + (0 if s.stakes_locked else s.staked)
        stake = min(wealth, s.cap_now - (s.staked if s.stakes_locked else 0))
        if stake <= 0:
            return BetPlan(None, reason="nothing to bet")
        need = (s.remaining or 0) - wealth
        mult, spot = self.ladder[-1]
        for m, label in self.ladder:
            if stake * m >= need:  # a win adds stake * m to wealth (the stake itself stays on the table)
                mult, spot = m, label
                break
        clear = [] if s.stakes_locked else sorted(k for k, v in s.stakes.items() if v > 0 and k != spot)
        return BetPlan(spot, clear, f"stake {stake} x{mult} on {spot} (owed {s.remaining}, wealth {wealth})")
