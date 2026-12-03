"""A tiny scripted stand-in for the game, for closed-loop tests of tyg.play.agent (no screen, no input).

It follows the confirmed rules the agent relies on (FACTS V17-V22, V29, V32, V43): cashback tray, All In capped by
the Bet Limit, All Out, lever -> wheel (PASS) -> settlement (SKIP, CONFIRM) -> room, winning stakes stay, PAY pays in
steps of target/12 while held, paying the rest ends the day. Spin outcomes are scripted (True = the bet spot won).
"""

from __future__ import annotations

from tyg.perception.phase import Phase
from tyg.play.agent import Obs
from tyg.play.policy import LADDER_31
from tyg.play.state import TARGETS, bet_cap

MULT = {label: m for m, label in LADDER_31}


class FakeGame:
    def __init__(self, outcomes, cash=25, tokens=4, day=1, paid=100, level=1, spins=3, stakes=None, tray=(10, 1)):
        self.outcomes = list(outcomes)
        self.cash, self.tokens, self.day, self.paid, self.level = cash, tokens, day, paid, level
        self.spins_left, self.stakes = spins, dict(stakes or {})
        self.tray = list(tray)
        self.leveled = False
        self.phase, self.prompt = Phase.ROOM, None
        self._queue: list[tuple[Phase, str | None]] = []
        self.now = 0.0
        self.actions: list[tuple] = []
        self.space_in_room = 0
        self.locked = True
        self.static_frames = 0   # >0: settlement opens with a monitor of static that looks like the room
        self._static_left = 0
        self.acted_in_static = 0
        self.balls = 1
        self.no_remove = False
        self.unhoverable: set[str] = set()
        self.chip_selected = False
        self.dead_spots: set[str] = set()  # Showdown "spots played on the previous spin become locked"
        self.baskets = {"Market Ball L": ("WIRE BALL", 2), "Market Ball R": ("BOMB BALL", 3)}

    # --- World protocol ----------------------------------------------------------------------------------------
    def clock(self) -> float:
        return self.now

    def observe(self) -> Obs:
        self.now += 0.05
        if self.phase == Phase.WHEEL and self.prompt is None:
            self._shown = getattr(self, "_shown", 0) + 1
            if self._shown >= 2:  # balls still rolling for a moment, then PASS appears
                self.prompt, self._shown = "pass", 0
        if self._static_left > 0:
            self._static_left -= 1
            if self._static_left == 0:
                self.phase, self.prompt = Phase.SETTLEMENT, "skip"
        room = self.phase == Phase.ROOM
        return Obs(self.phase, self.prompt, self.cash if room else None, self.tokens if room else None,
                   self.locked and room, self.now)

    def goto(self, view: str) -> None:
        self.actions.append(("goto", view))

    def hover_do(self, label: str, view: str, action: str, hold_ms: float = 40.0, max_tries=None,
                 expect=None, panel=False, wide=False) -> bool:
        if self.phase != Phase.ROOM:
            return False
        if label in self.unhoverable:
            return False
        if label == "PAY" and self.day_over:
            return False  # the day ended; the camera is leaving
        if action == "none":
            return True
        if label == "Cashback" and self.tray == [0, 0]:
            return False  # an empty tray shows no tooltip
        if label.startswith("Market Memento"):
            item = self.cages.get(label)
            if item is None or (expect is not None and not expect(item[0])):
                return False
            if self.tokens >= item[1]:
                self.tokens -= item[1]
                self.bought.append(item[0])
                del self.cages[label]
                if item[0] == "VENOM DRINK":  # +5 tokens, then "choose a pocket to transform into a Death Pocket"
                    self.tokens += 5
                    self.phase, self.prompt, self.convert = Phase.CONVERT, None, "venom"
                    self.locked = False
            self.actions.append((action, label))
            return True
        if label in ("Market Ball L", "Market Ball R"):
            item = self.baskets.get(label)
            if item is None or (expect is not None and not expect(item[0])):
                return False
            if self.tokens >= item[1]:
                self.tokens -= item[1]
                self.balls += 1
                del self.baskets[label]
            self.actions.append((action, label))
            return True
        if self._static_left > 0:
            self.acted_in_static += 1
        self.actions.append((action, label))
        cap = bet_cap(self.level)
        if label == "Cashback":
            self.cash += self.tray[0]
            self.tokens += self.tray[1]
            self.tray = [0, 0]
        elif label == "PAY":
            total = self.totals.get(self.day) or TARGETS[self.day]
            step = max(total // 12, 1)
            n = 1 if action == "click" else max(int(hold_ms / 400), 1)  # one click = one step
            pay = min(self.cash, step * n)  # not capped at the target: extra carries over (run39)
            self.cash -= pay
            self.paid += pay
            if self.paid >= total and self.day == 10:
                # campaign won (run 36): the camera turns to the open elevator, the HUD stays, PAY is gone
                self.won = True
                self.unhoverable.add("PAY")
            elif self.paid >= total and not self.instant_day_end:
                self.day_over = True  # the camera move comes later (run38 day 5): PAY just takes nothing more
            elif self.paid >= total:
                self.day += 1
                self.spins_left, self.leveled = 3, False
                self.tray = [self.paid // 10, 2]
                self.phase, self.prompt = Phase.DIALOGUE, "continue"
        elif label == "Upgrade Bet Limit":
            if not self.leveled and self.tokens >= self.level:
                self.tokens -= self.level
                self.level += 1
                self.leveled = True
        elif label == "LEVER":
            live = sum(v for k, v in self.stakes.items() if k not in self.dead_spots)
            if self.spins_left > 0 and live > 0:  # empty table (or only locked spots): the lever does nothing
                self.spins_left -= 1
                self.phase, self.prompt = Phase.WHEEL, None
        elif action == "hold_space":
            add = min(self.cash, cap - sum(self.stakes.values()))
            self.stakes[label] = self.stakes.get(label, 0) + add
            self.cash -= add
        elif action == "click" and label in MULT:  # one chip of the selected value (1)
            if self.cash >= 1 and self.chip_selected:
                self.stakes[label] = self.stakes.get(label, 0) + 1
                self.cash -= 1
        elif action == "tap_space":
            if not self.no_remove:
                self.cash += self.stakes.pop(label, 0)
        return True

    def press(self, key: str, hold_ms: float = 40.0) -> None:
        self.actions.append(("press", key, str(self.phase), self.prompt))
        if self.phase == Phase.ROOM:
            self.space_in_room += 1
            return
        if self.phase == Phase.WHEEL and self.prompt == "pass":
            if self.static_frames:
                self.phase, self.prompt, self._static_left = Phase.ROOM, None, self.static_frames
            else:
                self.phase, self.prompt = Phase.SETTLEMENT, "skip"
        elif self.phase == Phase.SETTLEMENT and self.prompt == "skip":
            self.prompt = "confirm"
        elif self.phase == Phase.SETTLEMENT and self.prompt == "confirm":
            win = self.outcomes.pop(0) if self.outcomes else False
            if win:
                self.cash += sum(v * MULT.get(k, 1) for k, v in self.stakes.items())
            else:
                self.stakes = {}
            self.tray[0] += self.paid // 10
            self.tray[1] += 1
            self.phase, self.prompt = Phase.ROOM, None
            total = self.totals.get(self.day, TARGETS.get(self.day, 0))
            if self.spins_left == 0 and self.paid < total and self.cash < total - self.paid:
                self.phase = Phase.RUN_END  # day over with the target unpaid (V52)
        elif self.phase == Phase.DIALOGUE:
            self.phase, self.prompt = Phase.ROOM, None

    relaunch_charges = 0          # the real game gives 1 a day (V31); 0 keeps older tests' outcome sequences
    relaunch_outcomes: list = []  # outcome of each relaunch (True = the bet wins)

    def wheel_result(self):
        if self.phase != Phase.WHEEL or self.prompt != "pass":
            return None, False
        win = self.outcomes[0] if self.outcomes else False
        return ("won" if win else "lost"), self.relaunch_charges > 0

    def relaunch(self):
        self.actions.append(("relaunch",))
        self.relaunch_charges -= 1
        new = self.relaunch_outcomes.pop(0) if self.relaunch_outcomes else True
        if self.outcomes:
            self.outcomes[0] = new
        else:
            self.outcomes.append(new)
        self.prompt = None  # the balls roll again

    def pointer_click(self, x: float, y: float) -> None:
        self.actions.append(("pointer_click", x, y, str(self.phase)))
        if self.phase == Phase.SHOWDOWN:
            self.phase, self.prompt = Phase.DIALOGUE, "continue"
        elif self.phase == Phase.CONVERT:
            self.death_pocket = (x, y)
            self.phase, self.prompt = Phase.DIALOGUE, "continue"
            self.locked = True  # back to mouse-look after the choice
        elif self.phase == Phase.OFFER:
            self.offer_click = (x, y)
            self.phase, self.prompt = Phase.ROOM, None
        elif self.phase == Phase.PAUSED:
            self.phase, self.prompt = Phase.ROOM, None
        elif self.phase == Phase.MENU:
            self.phase = Phase.CHAR_SELECT
        elif self.phase == Phase.CHAR_SELECT:
            self.phase, self.prompt = Phase.ROOM, None

    cages: dict = {}     # "Market Memento i" -> (name, price)
    bought: list = []

    def read_item(self, label):
        item = self.cages.get(label)
        return item[0] if item else None

    convert = "death"
    mic = False
    offer_cards = None

    def select_chip_1(self):
        self.actions.append(("chip_select",))
        self.chip_selected = True
        return True

    def end_run(self):
        self.actions.append(("end_run",))
        self.phase, self.prompt = Phase.RUN_END, None

    def find_mic(self):
        return (1300.0, 60.0) if self.mic and self.phase == Phase.ROOM else None

    mic_misses = 0  # clicks that miss the swinging microphone before one lands

    def click_mic(self, uv):
        self.actions.append(("mic_click",))
        if self.mic_misses > 0:
            self.mic_misses -= 1
            return False
        self.mic = False
        self.phase, self.prompt = Phase.OFFER, None
        return True

    def read_offers(self):
        from tyg.perception.offers import CardRead

        return self.offer_cards or [CardRead("SALESMAN", 0.9, 0.3), CardRead("SMALL COLLECTION", 0.9, 0.3),
                                    CardRead(None, 0.4, 0.0)]

    def convert_kind(self):
        return self.convert

    def green_pocket_xy(self):
        return (1209.0, 820.0)

    instant_day_end = True
    day_over = False
    vent_contents: str | None = None  # tool behind the vent grille ("SAW", ...)
    vent_open = False
    vent_trips = 0
    vent_kicks = 0

    endless_ok = True

    def enter_endless(self):
        """Elevator + collar: the host's welcome (CONTINUE), then day 11 with 3 spins."""
        if not self.endless_ok:
            return False
        self.day, self.spins_left, self.won = 11, 3, False
        self.unhoverable.discard("PAY")
        self.phase, self.prompt = Phase.DIALOGUE, "continue"
        return True

    spot_checks = 0
    tv_records: list = []

    def record_tv(self, tag):
        self.tv_records = [*self.tv_records, tag]

    def ensure_spot(self):
        self.spot_checks += 1

    def vent_visit(self, use=None, kick=False):
        """Walk to the vent and back (V83-V84): a kick opens it; a used SAW adds 2 spins today."""
        self.vent_trips += 1
        self.now += 30.0
        if kick:
            self.vent_kicks += 1
            self.vent_open = True
        tool = self.vent_contents if self.vent_open else None
        if tool is None:
            return "EMPTY"
        if use is not None and use(tool):
            if tool == "SAW":
                self.spins_left += 2
            self.vent_contents = None
            # after "SACRIFICE A HAND? YES" the game shows the target panel with CONTINUE (run37 day 3)
            self.phase, self.prompt = Phase.DIALOGUE, "continue"
            return f"{tool}:USED"
        return tool

    panel_found = True  # False: the panel is not found (camera pose drift, run 29)

    def read_panel(self):
        from tyg.perception.target_panel import PanelReading

        if not self.panel_found:
            return PanelReading(False)

        return PanelReading(True, spins=self.spins_left, day=self.day, paid=self.paid,
                            total=self.totals.get(self.day, TARGETS.get(self.day)))

    totals: dict = {}

    def think(self, kind: str) -> None:
        self.now += 0.1

    def wait(self, s: float) -> None:
        self.now += s

    def snapshot(self, tag: str) -> None:
        pass

    def game_moved_camera(self) -> None:
        self.actions.append(("moved",))
