"""Closed-loop play agent (PLAN.md v4 Phase 4): observe the phase -> run its handler -> verify -> repeat.

Everything game-facing goes through a `World` (live: tyg.play.live.LiveWorld; tests: a fake), so the loop logic is
tested offline. Safety rules enforced here (on top of the input driver's own interlocks):

* Space is only pressed outside the room when a bottom-right prompt (PASS / CONFIRM / CONTINUE / SKIP / NEXT BET)
  was seen in two consecutive observations: in the room, Space means All In / All Out on the hovered spot.
* Every room action is aimed with hover-verify (`World.hover_do`), and its effect is checked on the HUD.
* Any phase without a handler, a failed check, or no progress for `stuck_s` raises `Pause` with a reason; the
  runner then saves a screenshot and stops. A human (Claude) looks before anything continues.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from tyg.actuation.sendinput import InputRefused
from tyg.decision.day_planner import OPTIONS_31, Action, Day, Planner
from tyg.decision.mementos import BUY_MIN_VALUE, ON_BUY, Ctx, OnBuy, bet_bonus, is_memento, price, worth
from tyg.perception.item_icons import load_knowledge
from tyg.perception.offers import CARD_CLICK, LATER_CLICK, LEVELS, SLOTS, choose
from tyg.perception.phase import Phase
from tyg.play.policy import Baseline
from tyg.play.state import LAST_DAY, RunState, target_for

SPACE_PROMPTS = {
    Phase.WHEEL: {"pass", "next_bet"},
    Phase.SETTLEMENT: {"confirm", "skip"},
    Phase.DIALOGUE: {"continue", "skip"},
}
WAIT_PHASES = {Phase.LOADING, Phase.UNKNOWN}
def load_calibration() -> dict[str, tuple[int, int]]:
    """Measured (spins, wins) per bet spot: knowledge/bet_calibration.json (eval/calibrate_bets.py)."""
    import json

    path = Path(__file__).resolve().parents[3] / "knowledge" / "bet_calibration.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text())
    return {k: (v["spins"], v["wins"]) for k, v in raw.items() if not k.startswith("_")}


def load_pity() -> dict[str, list[float]]:
    """Win rate per bet spot after 0, 1, 2, 3+ consecutive lost spins (FACTS V72; eval/calibrate_bets.py)."""
    import json

    path = Path(__file__).resolve().parents[3] / "knowledge" / "bet_calibration.json"
    if not path.exists():
        return {}
    return {k: [(w + 1) / (n + 2) for n, w in v] for k, v in json.loads(path.read_text()).get("_pity", {}).items()}


# Menus (free cursor, FACTS V71; full-res points measured 2026-12-02)
RESUME_XY = (220, 305)          # pause menu: RESUME
NEW_RUN_XY = (196, 366)         # main menu: NEW RUN
ROLL_CAMERA_XY = (1726, 972)    # TONIGHT'S LINEUP: ROLL CAMERA (the first character, Eric, is selected)
SHOWDOWN_LEVER_XY = (1335, 500)  # Showdown machine lever, free-cursor click (run 01 days 4 and 7)
BALL_BASKETS = ("Market Ball L", "Market Ball R")  # knowledge/station_targets.json (market view)


class Pause(Exception):
    """Stop and hand over to a human: something the agent cannot handle safely."""


class HudLost(Pause):
    """The HUD was not readable for a few seconds (dark run-end sequence, transitions): retried by the loop."""


class SpotLocked(Exception):
    """The spot the agent aimed at was played on the previous spin and shows no tooltip: Showdown "bet spots played
    on the previous spin become locked" (V69, run33 day 10: 31 greyed out). The turn is re-planned without it."""


class StopRequested(Exception):
    """A configured stop condition was reached (not an error)."""


@dataclass
class Obs:
    phase: Phase
    prompt: str | None
    cash: int | None
    tokens: int | None
    locked: bool
    t: float = 0.0


class World(Protocol):
    def observe(self) -> Obs: ...
    def goto(self, view: str) -> None: ...
    def hover_do(self, label: str, view: str, action: str, hold_ms: float = 40.0,
                 max_tries: int | None = None, expect: Callable[[str], bool] | None = None,
                 panel: bool = False, wide: bool = False) -> bool: ...
    def press(self, key: str, hold_ms: float = 40.0) -> None: ...
    def pointer_click(self, x: float, y: float) -> None: ...
    def read_panel(self): ...  # PanelReading (tyg.perception.target_panel) or None, at the Market view
    def convert_kind(self) -> str | None: ...
    def find_mic(self) -> tuple[float, float] | None: ...
    def click_mic(self, uv: tuple[float, float]) -> bool: ...
    def read_offers(self) -> list: ...
    def read_item(self, label: str) -> str | None: ...  # known item name in a Market cage (hover, no click)
    def end_run(self) -> None: ...
    def select_chip_1(self) -> bool: ...
    def wheel_result(self) -> tuple[str | None, bool]: ...  # ("lost" / "won" / None, relaunch charge left)
    def relaunch(self) -> None: ...
    def green_pocket_xy(self) -> tuple[float, float] | None: ...
    def think(self, kind: str) -> None: ...
    def wait(self, s: float) -> None: ...
    def snapshot(self, tag: str) -> None: ...
    def game_moved_camera(self) -> None: ...
    # walk to the vent and back (V83-V84): the tool's name ("SAW", ...; + ":USED" if used), "EMPTY", or None
    def vent_visit(self, use: Callable[[str], bool] | None = None, kick: bool = False) -> str | None: ...
    def ensure_spot(self) -> None: ...  # walk back onto the table spot if the character is off it
    def enter_endless(self) -> bool: ...  # elevator, then the collar on the dark floor (V89, V93)
    def record_tv(self, tag: str) -> None: ...  # save the settlement TV (bet x multiplier = payout) for the model


@dataclass
class Limits:
    max_spins: int | None = None       # stop (cleanly) after this many lever pulls
    stop_after_days: int | None = None  # stop when this many days were cleared in this session
    max_s: float | None = None          # wall-clock budget
    stuck_s: float = 120.0              # no progress for this long -> Pause
    spin_wait_s: float = 60.0           # after the lever, "room" is only trusted after a confirmed settlement


@dataclass
class Agent:
    world: World
    state: RunState
    policy: Baseline = field(default_factory=Baseline)
    planner: Planner = field(default_factory=lambda: Planner(allin_only=True, calibration=load_calibration(),
                                                             pity=load_pity()))
    limits: Limits = field(default_factory=Limits)
    log: Callable[[dict], None] = lambda e: None
    state_path: Path | None = None
    clock: Callable[[], float] = time.monotonic

    spins: int = 0
    days_cleared: int = 0
    _cash_before_spin: int | None = None
    _in_spin: bool = False
    _settled: bool = False
    _spin_started: float = 0.0
    _showdown_clicks: int = 0
    _convert_clicks: int = 0
    _spin_kind: str = ""            # planner action of the current spin ("bet", "chip", "skip", ...)
    _relaunched: bool = False       # the Relaunch Button was used in this spin
    # Pay the target as soon as wealth covers it on these days (first, last): the day reward is 3 tokens per unused
    # spin (V21), and early tokens buy cheap Bet Limit levels. Token simulator (sim/token_sim.py, 900 runs, same
    # seeds, 2026-12-03): days 1-5 clear day 10 in 17.4 % vs 9.4 % never (days 1-3: 13.9 %, every day: 14.6 %),
    # at the cost of more runs lost before day 7 (84 % reach it vs 95 %).
    secure_early_days: tuple[int, int] | None = (1, 5)
    # Consumables (V82-V84): kick the vent at the start of day 1, then use what it held when it helps most.
    use_vents: bool = True
    # After the day-10 win, enter Endless (elevator + collar) and keep playing (tyg_play.py --endless).
    endless: bool = False
    _stuck_turns: int = 0          # room turns in a row that found the day lost but the game still waiting
    _tokens_now: int | None = None  # tokens from the last HUD read of this room turn (Memento bonuses)
    knowledge: dict = field(default_factory=load_knowledge)  # item name -> effect, rarity (knowledge/items.json)
    _offer_clicks: int = 0
    _tool_tries: dict = field(default_factory=dict)  # (day, tool) -> vent trips made to use it
    _prompt_seen: tuple[Phase, str | None] | None = None
    _last_progress: float = 0.0
    _last_phase: Phase | None = None

    # --- bookkeeping --------------------------------------------------------------------------------------------
    def _event(self, kind: str, **kw: object) -> None:
        self.log({"kind": kind, "day": self.state.day, **kw})

    def _save(self) -> None:
        if self.state_path is not None:
            self.state.save(self.state_path)

    def _progress(self) -> None:
        self._last_progress = self.clock()

    def _hud(self, timeout_s: float = 5.0) -> Obs:
        """A settled HUD reading in the room. The cash/token counters animate after every change (seen live
        2026-12-01: tokens still showed 10 for ~0.4 s after a Level Up that cost 6), so a value counts only when
        two room readings >= 0.3 s apart agree."""
        t0 = self.clock()
        prev: Obs | None = None
        while self.clock() - t0 < timeout_s:
            o = self.world.observe()
            if o.phase == Phase.ROOM and o.cash is not None:  # tokens may be unreadable (unseen digit)
                if prev is not None and (prev.cash, prev.tokens) == (o.cash, o.tokens) and o.t - prev.t >= 0.3:
                    return o
                if prev is None or (prev.cash, prev.tokens) != (o.cash, o.tokens):
                    prev = o
            elif o.phase != Phase.ROOM:
                prev = None  # an unreadable single frame keeps `prev`; leaving the room resets it
            self.world.wait(0.15)
        raise HudLost("HUD not readable (or not settling) in the room")

    def _hud_after(self, cash: int | None, tokens: int | None, wait_s: float = 2.5) -> Obs:
        """Settled HUD after an action that should change it: keep reading until it differs from (cash, tokens)
        or wait_s passes (then the unchanged value is the answer: the action did nothing)."""
        t0 = self.clock()
        while True:
            o = self._hud()
            changed = o.cash != cash or (tokens is not None and o.tokens != tokens)
            if changed or self.clock() - t0 >= wait_s:
                return o
            self.world.wait(0.2)

    def _do(self, label: str, view: str, action: str, hold_ms: float = 40.0) -> None:
        self.world.goto(view)
        if not self.world.hover_do(label, view, action, hold_ms):
            s = self.state
            if view == "table" and label in s.played_last:
                # Played on the previous spin: a Showdown lock (the board greys it out), not a pose error.
                s.lock_day = s.day
                self._event("spot_locked", label=label, played_last=list(s.played_last))
                self._save()
                raise SpotLocked(label)
            # Usually a pose error (all spiral tries see the same neighbour): find the pose again from the image
            # and retry once (run10, 2026-12-01: "31 - 36 Six Line" seen 15 times when aiming at 31 Straight).
            self._event("aim_retry", label=label, view=view)
            self.world.game_moved_camera()
            self.world.goto(view)
            if not self.world.hover_do(label, view, action, hold_ms, wide=True):
                bet_spot = view == "table" and any(o.label == label for o in OPTIONS_31)
                if bet_spot and len(s.blocked_today) < 3:
                    # Something on the table covers the spot's hover point (run37 day 4: a locked 50 chip on 31
                    # next to the 31-32-34-35 corner, every try read the corner above): plan without it today.
                    if s.blocked_day != s.day:
                        s.blocked_day, s.blocked = s.day, []
                    s.blocked.append(label)
                    self._event("spot_blocked", label=label)
                    self._save()
                    raise SpotLocked(label)
                raise Pause(f"could not verify hover on {label!r} ({view} view)")
        self._progress()

    # --- main loop ----------------------------------------------------------------------------------------------
    def run(self) -> str:
        start = self._last_progress = self.clock()
        try:
            if self.state.campaign_won and self.state.day <= LAST_DAY:
                self._go_endless()
            while True:
                if self.limits.max_s is not None and self.clock() - start > self.limits.max_s:
                    raise StopRequested("time budget used")
                if self.clock() - self._last_progress > self.limits.stuck_s:
                    raise Pause(f"no progress for {self.limits.stuck_s:.0f} s (phase {self._last_phase})")
                self.step()
        except StopRequested as e:
            self._event("stop", reason=str(e))
            return str(e)

    def step(self) -> None:
        o = self.world.observe()
        if o.phase != self._last_phase:
            self._event("phase", phase=str(o.phase), prompt=o.prompt)
            self.world.snapshot(f"phase_{o.phase}")
            if self._last_phase is not None and self._last_phase != Phase.ROOM:
                self.world.game_moved_camera()
            self._last_phase = o.phase
            self._progress()
        if o.phase == Phase.ROOM:
            self._prompt_seen = None
            if self._in_spin and not self._settled:
                # Settlement opens with a static-noise monitor that looks like the room (HUD, no prompt). Until a
                # settlement was confirmed, "room" means "wait"; after spin_wait_s it is accepted (logged).
                if self.clock() - self._spin_started < self.limits.spin_wait_s:
                    self.world.wait(0.25)
                    return
                self._event("warning", what="room without a confirmed settlement", after_s=self.limits.spin_wait_s)
            try:
                if self._in_spin:
                    self._finish_spin()
                self.room_turn()
            except SpotLocked:
                self._progress()  # re-plan next turn without the locked spot (event logged in _do)
            except (HudLost, InputRefused) as e:  # the watchdog (stuck_s) turns a lasting problem into a Pause
                # InputRefused: the game released the mouse lock (cutscene, run-end sequence) mid-action.
                self._event("retry", why=str(e))
                self.world.game_moved_camera()
                self.world.wait(0.5)
        elif o.phase in SPACE_PROMPTS:
            self._space_phase(o)
        elif o.phase in WAIT_PHASES:
            self.world.wait(0.25)
        elif o.phase == Phase.SHOWDOWN:
            self._showdown(o)
        elif o.phase == Phase.CONVERT:
            self._convert(o)
        elif o.phase == Phase.OFFER:
            self._offer(o)
        elif o.phase == Phase.RUN_END:
            self.world.snapshot("run_end")
            raise StopRequested("run ended (CUT! screen)")
        elif o.phase in (Phase.PAUSED, Phase.MENU, Phase.CHAR_SELECT):
            self._menu(o)
        else:
            raise Pause(f"phase {o.phase} has no handler yet")

    def _menu(self, o: Obs) -> None:
        """Pause menu -> RESUME. Main menu -> NEW RUN, then character select -> ROLL CAMERA, but only when this
        agent is at the start of a fresh run (it never abandons or replaces a run in progress). Each screen must be
        seen twice in a row before the click (like the Space prompts)."""
        key = (o.phase, "menu")
        if self._prompt_seen != key:
            self._prompt_seen = key
            self.world.wait(0.4)
            return
        self._prompt_seen = None
        s = self.state
        fresh = self.spins == 0 and s.day == 1 and s.spins_used <= 0
        if o.phase == Phase.PAUSED:
            xy, what = RESUME_XY, "resume"
        elif fresh:
            xy, what = (NEW_RUN_XY, "new_run") if o.phase == Phase.MENU else (ROLL_CAMERA_XY, "roll_camera")
        else:
            raise Pause(f"{o.phase} during a run in progress: not starting a new run on my own")
        self._event("menu", screen=str(o.phase), click=what)
        self.world.pointer_click(*xy)
        self._progress()
        self.world.wait(1.0)
        self.world.game_moved_camera()

    def _try_relaunch(self) -> bool:
        """Relaunch Button (1 charge a day, V31): throw the balls again when a real bet lost. Not for one-chip spins
        (a lost chip on 31 is what builds the pity streak) and only with a single spot staked (the centre display
        shows one bet at a time). True if the balls were relaunched."""
        s = self.state
        if self._relaunched or self._spin_kind != "bet" or sum(1 for v in s.stakes.values() if v > 0) != 1:
            return False
        result, charge = self.world.wheel_result()
        if result != "lost" or not charge:
            return False
        self.world.think("relaunch")
        self._event("relaunch", stakes=dict(s.stakes))
        self.world.relaunch()
        self._relaunched = True
        self._prompt_seen = None
        self._progress()
        return True

    def _space_phase(self, o: Obs) -> None:
        if o.prompt not in SPACE_PROMPTS[o.phase]:
            self._prompt_seen = None
            self.world.wait(0.2)
            return
        key = (o.phase, o.prompt)
        if self._prompt_seen != key:  # first sighting: confirm on the next observation
            self._prompt_seen = key
            self.world.wait(0.1)
            return
        if o.phase == Phase.WHEEL and o.prompt == "pass" and self._try_relaunch():
            return
        self.world.think("relaunch" if o.phase == Phase.WHEEL else "other")
        again = self.world.observe()  # the prompt must still be there right before the key
        if (again.phase, again.prompt) != key:
            self._prompt_seen = None
            return
        if o.phase == Phase.SETTLEMENT and o.prompt == "skip":
            # The TV shows "Bet x Multiplier = payout" cleanly before SKIP (at CONFIRM chips fly over it, run44):
            # kept as evidence for the payout model (ENDLESS_PLAN 4.1); spin_result logs the cash multiplier.
            self.world.record_tv(f"d{self.state.day:02d}_s{self.spins:03d}")
        self._event("press", key="space", phase=str(o.phase), prompt=o.prompt)
        self.world.press("space")
        if o.phase == Phase.SETTLEMENT and o.prompt == "confirm":
            self._settled = True
        self._prompt_seen = None
        self._progress()
        # Wait for the prompt to go away before another Space is possible: a second press that lands after the
        # game returned to the room would act on the hovered bet spot (All In / All Out).
        t0 = self.clock()
        while self.clock() - t0 < 3.0:
            self.world.wait(0.2)
            now = self.world.observe()
            if (now.phase, now.prompt) != key:
                break

    def _showdown(self, o: Obs) -> None:
        """Showdown day start (V36, every 3 days): "Pull the lever to see your NEXT showdown modifier". Free cursor;
        the Showdown machine's lever is clicked at a fixed screen point (run 01 days 4 and 7). Confirmed over two
        observations, at most two clicks per Showdown screen."""
        if o.locked:
            self.world.wait(0.3)
            return
        key = (Phase.SHOWDOWN, "lever")
        if self._prompt_seen != key:
            self._prompt_seen = key
            self.world.wait(0.2)
            return
        if self._showdown_clicks >= 2:
            raise Pause("Showdown lever clicked twice without leaving the Showdown screen")
        self.world.think("other")
        self._event("showdown_lever", n=self._showdown_clicks + 1)
        self.world.pointer_click(*SHOWDOWN_LEVER_XY)
        self._showdown_clicks += 1
        self._progress()
        t0 = self.clock()
        while self.clock() - t0 < 8.0:
            self.world.wait(0.3)
            if self.world.observe().phase != Phase.SHOWDOWN:
                self._showdown_clicks = 0
                break
        self._prompt_seen = None

    def _offer(self, o: Obs) -> None:
        """Offer screen (V25): read the three cards by their icons, take the best known one for this play style, or
        "I'll Answer Later" when nothing known is worth taking (unknown offers are never taken)."""
        if o.locked:
            self.world.wait(0.3)
            return
        key = (Phase.OFFER, "cards")
        if self._prompt_seen != key:
            self._prompt_seen = key
            self.world.wait(0.4)
            return
        if self._offer_clicks >= 2:
            raise Pause("offer screen still open after two clicks")
        cards = self.world.read_offers()
        idx = choose(cards)
        self.world.think("offer")
        self._event("offer", cards=[(c.title, round(c.score, 2), c.best_guess) for c in cards], pick=idx)
        if idx is None:
            self.world.pointer_click(*LATER_CLICK)
        else:
            self.world.pointer_click(*CARD_CLICK[idx])
            title = cards[idx].title
            self.state.ball_slots += SLOTS.get(title, 0)
            self.state.bet_level += LEVELS.get(title, 0)
            self.state.offers_taken.append(title)
        self._offer_clicks += 1
        self._progress()
        self._save()
        t0 = self.clock()
        while self.clock() - t0 < 8.0:
            self.world.wait(0.3)
            if self.world.observe().phase != Phase.OFFER:
                self._offer_clicks = 0
                break
        self._prompt_seen = None

    MIC_TRIES = 3  # per day: one try lost the offer on 5 days (the mic swings; FACTS V73)

    MARKET_TRAY_SHARE = 0.05  # visit the Market when the waiting cashback is worth >= 5 % of the money in play

    def _tray_estimate(self) -> float:
        """Cashback waiting in the tray: 10 % of the paid amount per spin since the last collection (V30)."""
        s = self.state
        last_day, last_spins = (s.cashback_at or [s.day, 0])[:2]
        spins = s.spins_used - last_spins if last_day == s.day else s.spins_used + 1
        return 0.10 * s.target_paid * max(spins, 0)

    def _market_due(self, cash: int | None) -> bool:
        """The walk to the Market (panel read + cashback) costs ~15 s a spin (2026-12-02: half of all play time).
        Go at the start of a day, when no spins are left (pay), when the HUD is unreadable, or when the cashback
        waiting there is a real share of the money in play."""
        s = self.state
        if s.spins_used <= 0 or s.spins_left <= 0 or cash is None or s.target_total is None:
            return True
        return self._tray_estimate() >= self.MARKET_TRAY_SHARE * max(cash + s.staked, 1)

    def _check_mic(self) -> bool:
        """Answer the host's question if the microphone hangs in the room. True if the offer opened.

        Day 1 has no offer (V25). A missed click or a mic not found yet is retried on later room turns of the same
        day, up to MIC_TRIES times; an opened offer ends the search for the day."""
        s = self.state
        if s.offer_day == s.day or s.day <= 1:
            return False
        s.mic_tries += 1
        if s.mic_tries >= self.MIC_TRIES:
            s.offer_day = s.day
        self._save()
        self.world.goto("table")
        uv = self.world.find_mic()
        self._event("mic", found=uv is not None, at=None if uv is None else [round(uv[0]), round(uv[1])])
        if uv is None:
            return False
        self.world.think("offer")
        opened = self.world.click_mic(uv)
        self._progress()
        if opened:
            s.offer_day = s.day
            self._save()
        else:
            self.world.game_moved_camera()
        return opened

    def _convert(self, o: Obs) -> None:
        """CONVERT screen. Only the Death Pocket choice (V37) is handled: the agent's bets all contain 31 (Black,
        3rd Dozen, 31-36...), so a green pocket (0 or 00) is the one that never kills its own bets."""
        if o.locked:
            self.world.wait(0.3)
            return
        key = (Phase.CONVERT, "death")
        if self._prompt_seen != key:
            self._prompt_seen = key
            self.world.wait(0.3)
            return
        kind = self.world.convert_kind()
        venom = self.state.pending_choice == "VENOM DRINK"
        if kind != "death" and not venom:
            raise Pause("CONVERT screen of an unknown kind (only the Death Pocket choice is handled)")
        if venom and kind != "death":
            # Venom Drink's "choose a pocket" (first live sighting expected): answered like the Death Pocket choice
            self.world.snapshot("venom_choice")
        xy = self.world.green_pocket_xy()
        if xy is None:
            raise Pause("Death Pocket choice: no green pocket found on the wheel")
        if self._convert_clicks >= 2:
            raise Pause("Death Pocket choice: two clicks without leaving the CONVERT screen")
        self.world.think("offer")
        self._event("death_pocket", x=round(xy[0]), y=round(xy[1]), source="venom" if venom else "showdown",
                    screen=kind)
        self.world.pointer_click(*xy)
        self._convert_clicks += 1
        self._progress()
        t0 = self.clock()
        while self.clock() - t0 < 8.0:
            self.world.wait(0.3)
            if self.world.observe().phase != Phase.CONVERT:
                self._convert_clicks = 0
                self.state.death_pockets += 1
                self.state.pending_choice = None
                self._save()
                break
        self._prompt_seen = None

    # --- spin accounting ------------------------------------------------------------------------------------------
    def _finish_spin(self) -> None:
        o = self._hud()
        before = self._cash_before_spin
        won = before is not None and o.cash is not None and o.cash > before
        staked = sum(v for v in self.state.stakes.values() if v > 0)
        # Effective multiplier of the spin (payout / stake), with what was owned: data for the payout model
        # (docs/ENDLESS_PLAN.md 4.2; the settlement TV is too animated to read reliably).
        mult = round((o.cash - before) / staked, 3) if won and staked > 0 else 0.0
        if not won:
            self.state.stakes = {}  # losing stakes are removed (V20); a Death Pocket removes all (V48)
        else:
            # A win means the main bet (the largest stake) hit; a leftover stake on another spot (All Out skipped)
            # only stays if it hit too, which the agent cannot see. Track the main bet only (run34: a 10 left on
            # 31 Straight on day 3 was believed alive on day 4, so All Out "returned nothing" and paused).
            live = {k: v for k, v in self.state.stakes.items() if v > 0}
            if len(live) > 1:
                main = max(live, key=lambda k: live[k])
                self._event("stakes_dropped", kept=main, dropped=sorted(k for k in live if k != main))
                self.state.stakes = {main: live[main]}
        # Pity (V72): every lost spin raises the next spin's chance on the Highest Bet's pockets; a win resets it.
        self.state.loss_streak = 0 if won else self.state.loss_streak + 1
        self.state.win_streak = self.state.win_streak + 1 if won else 0
        self._event("spin_result", cash=o.cash, tokens=o.tokens, cash_before=before, won=won,
                    stakes=dict(self.state.stakes), streak=self.state.loss_streak, staked=staked, mult=mult,
                    kind_bet=self._spin_kind, balls=self.state.balls, ball_names=list(self.state.ball_names),
                    mementos=list(self.state.mementos),
                    offers=list(self.state.offers_taken), level=self.state.bet_level, relaunched=self._relaunched)
        self._in_spin = False
        self._save()
        if self.limits.max_spins is not None and self.spins >= self.limits.max_spins:
            raise StopRequested(f"{self.spins} spins done")

    # --- the room: cashback -> pay -> level up -> bet -> lever ---------------------------------------------------
    def room_turn(self) -> None:
        o = self._hud()
        if not o.locked:
            self.world.wait(0.3)  # free cursor in the room (a panel is open?): wait; the watchdog limits this
            return
        s = self.state
        # 0a) Position: walks (vent trips, this run or an earlier one: the position survives RESTART) can leave the
        #     character off the spot all station targets assume; check once a day (user report, run40: the panel
        #     misread from too far away, the Market's right cage never hovered).
        if self.use_vents and s.spot_day != s.day:
            self.world.ensure_spot()
            s.spot_day = s.day
            self._save()
        here = [s.day, s.spins_used]
        market = self._market_due(o.cash)
        if market:
            self.world.goto("market")
            self._sync_panel(self.world.read_panel())
            here = [s.day, s.spins_used]
        else:
            self._event("market_skipped", tray_est=round(self._tray_estimate()), cash=o.cash)
        # The tray fills per spin and with the day reward (V21, V30); an empty tray shows no tooltip (2026-12-01),
        # so it is only visited when something can be in it, and an unverified hover there is not an error.
        if market and here != s.cashback_at and not (s.day == 1 and s.spins_used == 0):
            self.world.goto("market")
            took = self.world.hover_do("Cashback", "market", "click", max_tries=3)
            s.cashback_at = here
            if took:
                self._progress()
                o = self._hud_after(o.cash, o.tokens, wait_s=1.5)
            self._event("cashback", took=took, cash=o.cash, tokens=o.tokens)
        cash, tokens = o.cash, o.tokens

        # 0b) Consumables in the vent: look on day 1 (kick once), use when a rule says so.
        if self.use_vents and cash is not None and self._vent_turn(cash):
            return  # a tool was used: the game cuts to the target panel (CONTINUE), handled by step()

        # 0) The host's question (offer): it can add ball slots, so it comes before buying balls.
        if self._check_mic():
            return  # the offer screen is handled by step()

        # 1) Upgrades (tokens): the Bet Limit first, then balls with what is left. A level doubles every later bet;
        #    token simulator (sim/token_sim.py, 300 runs, 2026-12-03): Level Up first + levels-first offer values
        #    8.40 mean days vs 8.12 for balls first, day 9 cleared 55 % vs 44 %.
        if tokens is not None and self.policy.should_level_up(s, cash, tokens):
            self.world.think("shop")
            try:
                self._do("Upgrade Bet Limit", "table", "click")
            except Pause:
                # A padlocked machine shows no tooltip (run47 day 10 Showdown): no upgrade today, play on.
                s.leveled_today = True
                self._event("level_up", ok=False, level=s.bet_level, tokens=tokens, why="locked (no tooltip)")
                self._save()
                self.world.game_moved_camera()
                return
            o = self._hud_after(cash, tokens)
            # Any token drop = upgraded: the cost is the level (V32/V46) but Showdown modifiers change it
            # ("Bet Limit Upgrade Machine costs +2 Tokens", run15 day 4); the padlock spends nothing.
            ok = o.tokens is not None and o.tokens < tokens
            if ok:
                s.bet_level += 1
            s.leveled_today = True
            self._event("level_up", ok=ok, level=s.bet_level, tokens=o.tokens)
            tokens = o.tokens if o.tokens is not None else tokens
            self._save()
        if tokens is not None and self.policy.should_buy_ball(s, tokens):
            cash, tokens = self._buy_balls(cash, tokens)

        # 1b) Mementos: survey the four Market cages once a day and buy what helps the agent's bets (step 2).
        if tokens is not None and s.shop_day != s.day:
            tokens = self._shop_mementos(tokens)
            if s.pending_choice:
                return  # Venom Drink's pocket choice is on screen: step() handles it

        # 2) Nothing owed by the tracked numbers, yet the day is still on: find out why before deciding (run41 day 4
        #    ended unnoticed; the agent then paid into day 5's target one click at a time).
        if s.remaining == 0 and s.day != LAST_DAY:
            if self._day_end_check() == "ended":
                self._event("day_cleared", day=s.day)
                s.new_day()
                self.days_cleared += 1
                self.world.game_moved_camera()
                self._save()
            return

        # 3) Decide with the day planner (look-ahead over today's spins and tomorrow's target).
        self._tokens_now = tokens
        act = self._decide(cash)
        if act is None:  # owed amount unknown: fall back to the scripted baseline
            pay = self.policy.pay_plan(s, cash)
            if pay is not None:
                self._pay(pay[0], pay[1], cash)
                return
            plan = self.policy.bet_plan(s, cash)
            opt = next((o for o in OPTIONS_31 if o.label == plan.spot), None)
            act = Action("bet", opt) if opt is not None else Action("skip")
        self.world.think("bet")
        if act.kind == "stuck":
            if s.spins_left > 0 and cash + s.staked < 1:
                # Soft lock: no money, nothing on the table, the lever needs a bet (V62). End the run.
                self._event("soft_lock", cash=cash, staked=s.staked, spins_left=s.spins_left)
                self.world.end_run()
                return
            # No spins and not enough money: the game ends the day itself (CUT! or Health Insurance's +2 spins).
            # If it keeps waiting in the room instead, a spin is left that the agent did not see (run29 day 1: the
            # panel was not found, so Health Insurance's 2 extra spins went unnoticed): assume one and play it.
            # If there is really none, the lever does nothing and the lever check stops the agent.
            self._stuck_turns += 1
            if s.spins_left <= 0 and self._stuck_turns >= 3 and cash + s.staked >= 1:
                s.spins_used -= 1
                s.insurance_used = True
                self._stuck_turns = 0
                self._event("assume_extra_spin", spins_left=s.spins_left)
                self._save()
                return
            self.world.wait(1.0)
            return
        if act.kind == "secure":
            clear = [] if cash >= s.remaining else sorted(k for k, v in s.stakes.items() if v > 0)
            self._pay(s.remaining, clear, cash)
            return
        if act.kind == "squeeze":
            cash = self._pay_partial(cash)
        if act.kind == "bet" and act.option is not None:
            for spot in sorted(k for k, v in s.stakes.items() if v > 0 and k != act.option.label):
                cash = self._all_out(spot, cash)
                if s.stakes_locked:
                    break
            if s.staked < s.cap_now and cash > 0:
                cash = self._all_in(act.option.label, cash, tokens)
        if act.kind in ("skip", "chip") and not s.stakes_locked:
            # One chip only: take back stakes left from a win, so nothing else rides on this spin.
            for spot in sorted(k for k, v in s.stakes.items() if v > 0):
                cash = self._all_out(spot, cash)
        if s.staked <= 0:  # the lever does nothing with an empty table (2026-12-01): one chip
            # "chip": on straight 31, which usually loses and so builds the pity streak for the next All In;
            # otherwise on Black, which usually wins (cheap spin for cashback).
            cash = self._one_chip("31 Straight" if act.kind == "chip" else "Black", cash)

        self._stuck_turns = 0
        self._cash_before_spin = cash
        self._spin_kind = act.kind if s.staked > 1 or act.kind in ("chip", "skip") else "chip"
        self._relaunched = False
        self._do("LEVER", "table", "click")
        if not self._wait_phase({Phase.WHEEL}, 10.0):
            # Showdown "bet spots played on the previous spin become locked" (run25 day 10): a stake left on a locked
            # spot does not count, so the lever does nothing. One chip on a spot not played yet, then pull again.
            spare = next((o for o in ("3rd Dozen", "31 - 36 Six Line", "Black") if s.stakes.get(o, 0) <= 0), None)
            if spare is None or cash < 1:
                raise Pause("lever pulled but no wheel phase (no spins left?)")
            self._event("lever_retry", spot=spare)
            cash = self._one_chip(spare, cash)
            self._cash_before_spin = cash
            self._do("LEVER", "table", "click")
            if not self._wait_phase({Phase.WHEEL}, 10.0):
                raise Pause("lever pulled twice (second time with a chip on a fresh spot) but no wheel phase")
        s.spins_used += 1
        self.spins += 1
        s.played_last = sorted(k for k, v in s.stakes.items() if v > 0)
        self._in_spin, self._settled, self._spin_started = True, False, self.clock()
        self._event("spin", n=self.spins, spins_used=s.spins_used, staked=s.staked)
        self._save()

    # --- consumables in the vent (V82-V84, RESEARCH "User notes") ----------------------------------------------
    def _tool_wanted(self, tool: str, cash: int) -> bool:
        """When a tool lying in the vent is worth the trip (~30 s) and the body part."""
        s = self.state
        if tool == "SAW":
            # +2 spins today (tooltip, V83). On the day's last spin with the target not covered: then it decides
            # whether the run goes on. Health Insurance (+2 spins, once per run, automatic) comes first unless the
            # day is late (the Saw is worth most on the big days).
            owed = s.remaining
            return (s.spins_left == 1 and owed is not None and owed > 0 and cash + s.staked < owed
                    and (s.insurance_used or s.day >= 8))
        if tool == "SCISSORS":
            # Cancels the current Showdown rule (user notes). Day 10's rules all hurt the agent (locked spots, most
            # played spot pays half, Target +50 %: RESEARCH, Steam guide): use at the start of day 10.
            return s.day == 10 and s.spins_used == 0
        if tool in ("PLIERS", "PINCERS"):
            # Cashback at once (10 % of the paid target per collection, V30): largest on day 10.
            return s.day == 10 and s.spins_used == 0
        return False  # SCALPEL (Eric's eye ball: not modelled yet), SYRINGE (nothing removed to restore)

    def _vent_turn(self, cash: int) -> bool:
        """Look into the vent on day 1, use its tool when a rule says so. True when a tool was used (the game then
        takes the camera, so the room turn ends)."""
        s = self.state
        if not s.vent_kicked and s.day == 1 and s.spins_used == 0:
            self.world.think("other")
            res = self.world.vent_visit(use=None, kick=True)
            s.vent_kicked = True
            s.vent_tool = res or "UNKNOWN"
            self._event("vent_scout", tool=res)
            self._progress()
            self._save()
            return False
        tool = s.vent_tool
        if tool is None or tool in ("EMPTY", "UNKNOWN") or tool in s.tools_used:
            return False
        tries = self._tool_tries.get((s.day, tool), 0)
        if tries >= 2 or not self._tool_wanted(tool, cash):
            return False
        self._tool_tries[(s.day, tool)] = tries + 1
        self.world.think("other")
        res = self.world.vent_visit(use=lambda t: t == tool, kick=False)
        self._progress()
        used = res == f"{tool}:USED"
        self._event("tool_use", tool=tool, result=res, used=used)
        if used:
            s.tools_used.append(tool)
            if tool == "SAW":
                s.spins_used -= 2  # +2 spins today; the next panel read confirms
            self.world.game_moved_camera()
        elif res is not None and res.split(":")[0] != tool:
            s.vent_tool = res.split(":")[0]  # something else (or nothing) lies there now
        self._save()
        return used

    def _sync_panel(self, pr) -> None:
        """The target panel is the truth for day, paid/total and spins left (FACTS V56: targets differ per run).
        Fields that were not read confidently keep the tracked values."""
        if pr is None or not pr.found:
            return
        s = self.state
        before = (s.day, s.target_paid, s.target_total, s.spins_left)
        if pr.day is not None and pr.day < s.day:
            # Days only go forward: run40 read "DAY 2" as 1 from too far away, went back to day 1 and paid it again
            # and again.
            self._event("panel_rejected", field="day", read=pr.day, tracked=s.day)
        elif pr.day is not None and pr.day != s.day:
            while s.day < pr.day:
                s.new_day()
                self.days_cleared += 1  # the day ended without the agent's own pay path seeing it (run25 summary)
        if pr.total is not None:
            s.target_total_override = pr.total
        if pr.paid is not None and pr.paid >= s.target_paid:
            # Paid never goes down in a run (it carries over); a lower read is a misread (run28 day 9: "2M" -> 254
            # made the agent think it could not pay 8M with 9.19M in hand, and it stalled).
            s.target_paid = pr.paid
        elif pr.paid is not None:
            self._event("panel_rejected", field="paid", read=pr.paid, tracked=s.target_paid)
        if pr.spins is not None:
            if before[0] == s.day and before[3] == 0 and pr.spins > 0 and not s.insurance_used:
                s.insurance_used = True  # 0 spins left became more: Health Insurance (V44), once per run
                self._event("insurance_used", spins=pr.spins)
            s.spins_used = s.day_spins - pr.spins  # negative when an item added spins (Health Insurance +2)
        after = (s.day, s.target_paid, s.target_total, s.spins_left)
        self._event("panel", day=pr.day, spins=pr.spins, paid=pr.paid, total=pr.total, cashback=pr.cashback,
                    changed=before != after)
        if before != after:
            self._save()

    def _buy_balls(self, cash: int, tokens: int) -> tuple[int, int]:
        """Buy balls from the Market counter (two baskets beside the reroll bell; one click buys, V23). Each basket
        is tried once per day; the item panel must name a ball ("... BALL") and the purchase must cost tokens."""
        s = self.state
        for label in BALL_BASKETS:
            if not self.policy.should_buy_ball(s, tokens):
                break
            if label in s.market_tried:
                continue
            s.market_tried.append(label)
            self.world.think("shop")
            self.world.goto("market")
            # Market items name themselves in the large bottom panel, in capitals ("SPIKY BALL").
            ok = self.world.hover_do(label, "market", "click", max_tries=4, expect=lambda t: t.endswith(" BALL"),
                                     panel=True)
            if not ok:
                self._event("buy", basket=label, ok=False, why="no ball under the crosshair")
                continue
            self._progress()
            o = self._hud_after(cash, tokens)
            spent = (tokens - o.tokens) if o.tokens is not None else 0
            name = getattr(self.world, "last_hover_text", None)  # the verified panel title ("SPIKY BALL")
            if spent > 0:
                s.balls += 1
                if name:
                    s.ball_names.append(name)
            self._event("buy", basket=label, ok=spent > 0, spent=spent, balls=s.balls, tokens=o.tokens, name=name)
            cash, tokens = o.cash, (o.tokens if o.tokens is not None else tokens)
            self._save()
        return cash, tokens

    MEMENTO_CAGES = ("Market Memento 1", "Market Memento 2", "Market Memento 3", "Market Memento 4")

    def _ctx(self) -> Ctx:
        s = self.state
        return Ctx(tokens=self._tokens_now or 0, memento_slots=s.memento_slots, mementos=s.mementos_in_slots,
                   ball_slots=s.ball_slots, balls=s.balls, last_spin=s.spins_left <= 1, win_streak=s.win_streak,
                   death_pockets=s.death_pockets)

    def _shop_mementos(self, tokens: int) -> int:
        """Read the four Memento cages (a known item name per cage), then buy the most valuable affordable ones.
        Prices follow rarity (2/3/5/7 tokens); a purchase counts only if the tokens dropped. Once a day: the Market
        restocks daily (V35). Returns the tokens left."""
        s = self.state
        s.shop_day = s.day
        self._save()
        if tokens < 2:
            return tokens
        self.world.think("shop")
        self.world.goto("market")
        seen: dict[str, str] = {}
        for cage in self.MEMENTO_CAGES:
            name = self.world.read_item(cage)
            if name is not None and is_memento(name, self.knowledge):
                seen[cage] = name
        self._tokens_now = tokens
        ranked = sorted(((worth(n, s.mementos, self._ctx()), price(n, self.knowledge), cage, n)
                         for cage, n in seen.items()), reverse=True)
        self._event("market_mementos", seen=seen, ranked=[(n, v, p) for v, p, _, n in ranked], tokens=tokens)
        for value, cost, cage, name in ranked:
            if value < BUY_MIN_VALUE or cost > tokens:
                continue
            self.world.think("shop")
            if name == "VENOM DRINK":
                s.pending_choice = name  # its pocket-choice screen replaces the room at once (no HUD to read)
                self._save()
            ok = self.world.hover_do(cage, "market", "click", max_tries=4, expect=lambda t, n=name: t == n,
                                     panel=True)
            if ok and name == "VENOM DRINK" and self.world.observe().phase == Phase.CONVERT:
                s.mementos.append(name)
                self._event("buy_memento", name=name, value=value, price=cost, ok=True, spent=cost, tokens=None)
                self._progress()
                self._save()
                return tokens - cost + 5
            if name == "VENOM DRINK":
                s.pending_choice = None
            o = self._hud_after(None, tokens)
            spent = tokens - o.tokens if (ok and o.tokens is not None) else 0
            self._event("buy_memento", name=name, value=value, price=cost, ok=spent > 0, spent=spent,
                        tokens=o.tokens)
            if spent > 0:
                tokens = o.tokens
                s.mementos.append(name)
                eff = ON_BUY.get(name, OnBuy())
                s.bet_level += eff.bet_levels
                s.memento_slots += eff.memento_slots
                s.ball_slots += eff.ball_slots
                self._progress()
                if name == "VENOM DRINK":
                    # "Choose a pocket to transform into a Death Pocket": a pocket-choice screen follows; the room
                    # turn ends and step() answers it (_convert, a green pocket: none of the agent's bets covers it)
                    s.pending_choice = name
                    self._save()
                    return tokens
                self._save()
        return tokens

    def _decide(self, cash: int) -> Action | None:
        s = self.state
        owed, total = s.remaining, s.target_total
        if owed is None or total is None:
            return None
        w = cash + (0 if s.stakes_locked else s.staked)
        step = max(total / 12.0, 1.0)
        ctx = self._ctx()
        bonus = {o.label: bet_bonus(s.mementos, o.label, ctx) for o in OPTIONS_31}
        sure_black = "SEALED CONTRACT" in s.mementos and s.balls >= 3
        today = Day(owed=float(owed), spins=s.spins_left, balls=s.balls, cap=float(s.cap),
                    cashback=0.10 * s.target_paid, death=s.death_pockets, step=step, late_game=s.late_game,
                    streak=s.loss_streak, bonus=bonus, sure_black=sure_black)
        # Past the table: Endless grew x6 from day 10 to 11 (50M -> 300M, V81); earlier days x3-5.
        nxt = target_for(s.day + 1) or total * (6.0 if s.day >= LAST_DAY else 3.5)
        tomorrow = Day(owed=float(max(nxt - total, 1)), spins=s.day_spins, balls=s.balls, cap=float(s.cap * 2),
                       cashback=0.10 * total, death=s.death_pockets, step=nxt / 12.0, late_game=s.late_game,
                       bonus=bonus, sure_black=sure_black)
        act = self.planner.decide(float(w), today, tomorrow, exclude=frozenset(s.locked_spots))
        early = self.secure_early_days
        if (early is not None and early[0] <= s.day <= early[1] and w >= owed and s.spins_left > 0
                and act.kind != "secure"):
            self._event("secure_early", planner=act.describe(), reward_tokens=3 * s.spins_left)
            act = Action("secure", value=act.value, alternatives=act.alternatives)
        self._event("decision", action=act.describe(), value=round(act.value, 4), wealth=w, owed=owed,
                    spins_left=s.spins_left, balls=s.balls, cap=today.cap_at(s.spins_left), streak=s.loss_streak,
                    alternatives=act.alternatives[:4], **({"locked": sorted(s.locked_spots)} if s.locked_spots else {}))
        return act

    def _all_in(self, spot: str, cash: int, tokens: int | None) -> int:
        s = self.state
        self._do(spot, "table", "hold_space", hold_ms=1800)
        o = self._hud_after(cash, tokens)
        added = cash - o.cash
        if added < 0:
            raise Pause(f"cash rose by {-added} after All In on {spot}")
        s.stakes[spot] = s.stakes.get(spot, 0) + added
        self._event("all_in", spot=spot, added=added, cash=o.cash, staked=s.staked)
        if o.cash > 0 and added > 0:
            # Cash left over: All In filled the table to the real Bet Limit. Compare it with the tracked cap (Raven
            # Skull's levels, offers, Showdown changes); the measurement the Endless plan needs (4.3, item 1).
            ratio = s.staked / max(s.cap_now, 1)
            self._event("cap_seen", staked=s.staked, tracked=s.cap_now, ratio=round(ratio, 3), level=s.bet_level,
                        raven_levels=s.raven_levels, death_pockets=s.death_pockets,
                        raven="RAVEN SKULL" in s.mementos)
            extra = round(math.log2(ratio)) if ratio > 0 else 0
            if extra != 0 and abs(ratio - 2.0 ** extra) < 0.05 * 2.0 ** extra:
                # The game allows a different cap than tracked, by whole Bet Limit levels: plan with the measured
                # cap for the rest of the DAY only. run47: day 7's 2 random Death Pockets (x4 with Raven Skull)
                # were gone by day 10; Raven Skull broke after day 10's first payout (Showdown "rightmost Memento
                # breaks after payout", V94); the cap is measured again at the next day's first All In.
                s.level_adj_day, s.level_adj = s.day, (s.level_adj if s.level_adj_day == s.day else 0) + extra
                self._event("cap_adjusted", levels=extra, today=s.level_adj)
        self._save()
        return o.cash

    def _one_chip(self, spot: str, cash: int) -> int:
        """Smallest bet: one click on the spot adds one chip of the selected value (the 1-chip unless changed)."""
        s = self.state
        self._do(spot, "table", "click")
        o = self._hud_after(cash, None)
        added = cash - o.cash
        if added <= 0 and self.world.select_chip_1():  # no chip selected yet: select the 1-chip, click again
            self._do(spot, "table", "click")
            o = self._hud_after(cash, None)
            added = cash - o.cash
        if added <= 0:
            raise Pause(f"one-chip bet on {spot} did not change the cash")
        s.stakes[spot] = s.stakes.get(spot, 0) + added
        self._event("one_chip", spot=spot, added=added, cash=o.cash)
        self._save()
        return o.cash

    def _pay_partial(self, cash: int) -> int:
        """Squeeze: pay all but the last PAY step with single clicks (one click = one step, measured 2026-12-01),
        so the day goes on and every remaining spin pays cashback on the larger paid amount (V30)."""
        s = self.state
        step = max(int(s.target_total / 12), 1)
        paid = 0
        for _ in range(12):
            if s.remaining - paid <= step:  # the next click would finish the day
                break
            if not self.world.hover_do("PAY", "market", "click"):
                break
            self._progress()
            o = self._hud_after(cash, None, wait_s=1.5)
            drop = cash - o.cash
            if drop <= 0:
                break
            paid += drop
            cash = o.cash
        s.target_paid += paid
        self._event("squeeze", paid=paid, target_paid=s.target_paid, remaining=s.remaining)
        self._save()
        return cash

    def _all_out(self, spot: str, cash: int) -> int:
        self.world.goto("table")
        if not self.world.hover_do(spot, "table", "tap_space"):
            # The old stake could not be hovered (e.g. a chip covers a thin split): leave it on the table; it still
            # counts toward the Bet Limit, and the next All In fills up to the limit around it.
            self._event("all_out_skipped", spot=spot)
            return cash
        self._progress()
        o = self._hud_after(cash, None)
        back = o.cash - cash
        if back <= 0:
            if self.state.stakes_locked:
                # Already a no-remove day: this stake was not where the agent believed (lost earlier); forget it.
                self.state.stakes.pop(spot, None)
                self._event("stake_gone", spot=spot)
                self._save()
                return o.cash
            # Showdown modifier "You cannot remove placed bets" (2026-12-01): the stake stays; plan around it.
            self.state.no_remove_day = self.state.day
            self._event("stakes_locked", spot=spot)
            self._save()
            return o.cash
        self.state.stakes.pop(spot, None)
        self._event("all_out", spot=spot, returned=back, cash=o.cash)
        self._save()
        return o.cash

    def _pay(self, amount: int, clear: list[str], cash: int) -> None:
        s = self.state
        for spot in clear:
            cash = self._all_out(spot, cash)
            if s.stakes_locked:
                return  # cannot take stakes back today: the next room turn bets instead
        self.world.think("other")
        paid_total = 0
        left_room = False
        # PAY by single clicks: one click pays one step (1/12 of the day's target, measured 2026-12-01). Holding PAY
        # keeps paying past the target (run39: 250 paid with 100 owed on day 1, 93,000 with 22,000 owed on day 5);
        # the extra counts toward later days (V22) but cannot be bet any more.
        hold = amount > 14 * max((s.target_total or amount) / 12, 1)  # many steps: hold in chunks instead
        for _ in range(8 if hold else 16):
            if not self.world.hover_do("PAY", "market", "hold_click" if hold else "click", 2500 if hold else 40):
                if paid_total > 0:
                    # PAY paid, then vanished: the game took the camera with the HUD still up (run 36 day 10: the
                    # elevator opened after 40M of a 50M target the agent believed was 75M).
                    left_room = True
                    self._event("pay_target_gone", paid=paid_total)
                break
            self._progress()
            o = self._after_pay(cash, 1.2 if not hold else 0.0)
            if o.phase != Phase.ROOM or o.cash is None:
                left_room = True  # paying the rest ends the day at once (A16): the game takes the camera
                break
            drop = cash - o.cash
            paid_total += max(drop, 0)
            cash = o.cash
            if paid_total >= amount or drop <= 0:
                break
        if left_room and paid_total < amount:
            paid_total = amount  # only a full payment ends the day; the last step was not readable
        s.target_paid += paid_total
        self._event("pay", paid=paid_total, target_paid=s.target_paid, remaining=s.remaining, left_room=left_room)
        if paid_total <= 0:
            raise Pause(f"held PAY but cash did not drop (owed {amount})")
        if s.remaining == 0 and not left_room and s.day != LAST_DAY:
            verdict = self._day_end_check()
            if verdict != "ended":
                return  # "raised": pay the rest on the next turn; "synced": the panel already moved the day on
        if s.remaining == 0:
            self._event("day_cleared", day=s.day)
            if s.day == LAST_DAY:
                # Campaign won. The elevator (Endless) or stairs (exit) choice is left to a human (RESEARCH: Endless
                # leaderboards), so the agent stops here without touching anything.
                self.days_cleared += 1
                s.campaign_won = True
                self._event("campaign_won", day=s.day)
                self._save()
                if not self.endless:
                    raise StopRequested(f"campaign won: day {s.day} cleared")
                self._go_endless()
                return
            s.new_day()  # the paid amount carries over to the next day's target (V22, V29)
            self.days_cleared += 1
            self.world.game_moved_camera()
            self._save()
            if self.limits.stop_after_days is not None and self.days_cleared >= self.limits.stop_after_days:
                raise StopRequested(f"{self.days_cleared} day(s) cleared")
        else:
            self._save()

    def _go_endless(self) -> None:
        """The day-10 win leaves the run waiting at the open elevator: enter Endless (or stop, as before)."""
        s = self.state
        if not self.endless:
            raise StopRequested("campaign won: Endless not enabled (tyg_play.py --endless)")
        if not self.world.enter_endless():
            raise Pause("Endless: the collar on the dark floor was not found")
        self._event("endless_entered", day=s.day + 1)
        s.new_day()
        s.spot_day = 0  # the walk to the collar left the character off the spot
        self.world.game_moved_camera()
        self._progress()
        self._save()

    def _day_end_check(self) -> str:
        """The tracked target is met but the game did not visibly end the day. Returns "ended" (the caller clears
        the day), "synced" (the panel showed a later day and the state moved on), or "raised" (same day: the real
        target is larger, e.g. Showdown "Target +25 %", run38 day 4: 10,000 not 8,000).

        The panel's day decides: PAY alone cannot tell "same day, bigger target" from "already the next day" (run41
        day 4 ended unnoticed and the agent kept paying day 5's target one click at a time)."""
        s = self.state
        day0 = s.day
        self.world.wait(2.0)  # the camera may leave a few seconds late (run38 day 5)
        o = self.world.observe()
        if o.phase != Phase.ROOM or o.cash is None:
            return "ended"
        self.world.goto("market")
        pr = self.world.read_panel()
        found = pr is not None and pr.found
        if found and pr.day is not None and pr.day > day0:
            self._sync_panel(pr)
            self.world.game_moved_camera()
            self._save()
            return "synced"
        if found and pr.paid is not None and pr.total is not None:
            if pr.paid >= pr.total:
                return "ended"  # paid in full; the camera has not left yet
            if pr.total <= (s.target_total or 0) and pr.paid < s.target_paid:
                # Same day, and the panel shows less paid than tracked: the tracking over-counted a payment (run47
                # day 1: 204 tracked, panel 195 / 200, the agent looped on "nothing owed"). Here the panel wins.
                self._event("paid_corrected", tracked=s.target_paid, now=pr.paid, total=pr.total)
                s.target_paid = pr.paid
                s.target_total_override = pr.total
                self._save()
                return "raised"
            bigger = pr.total  # the panel's own total: exact
        elif not self.world.hover_do("PAY", "market", "none", max_tries=3):
            return "ended"
        else:
            bigger = next((round(s.target_total * f) for f in (1.25, 1.5, 2.0)
                           if s.target_total * f > s.target_paid), s.target_paid * 2)
        self._event("target_raised", tracked=s.target_total, now=bigger, panel_day=None if pr is None else pr.day)
        s.target_total_override = bigger
        self._save()
        return "raised"

    def _after_pay(self, cash: int, wait_s: float) -> Obs:
        """First reading after a PAY action that shows the cash changed, the room left (day over), or wait_s gone."""
        t0 = self.clock()
        while True:
            o = self.world.observe()
            if o.phase != Phase.ROOM or (o.cash is not None and o.cash != cash):
                if o.phase == Phase.ROOM:
                    self.world.wait(0.35)  # the counter animates: take the settled value
                    o2 = self.world.observe()
                    if o2.phase == Phase.ROOM and o2.cash is not None:
                        o = o2
                return o
            if self.clock() - t0 >= wait_s:
                return o
            self.world.wait(0.15)

    def _room_stays(self, seconds: float) -> bool:
        """True if the room (with a readable HUD) stays on screen for `seconds`: a paid-off day ends at once, the
        game taking the camera (A16)."""
        t0 = self.clock()
        while self.clock() - t0 < seconds:
            o = self.world.observe()
            if o.phase != Phase.ROOM or o.cash is None:
                return False
            self.world.wait(0.25)
        return True

    def _wait_phase(self, phases: set[Phase], timeout_s: float) -> bool:
        t0 = self.clock()
        while self.clock() - t0 < timeout_s:
            if self.world.observe().phase in phases:
                return True
            self.world.wait(0.2)
        return False
