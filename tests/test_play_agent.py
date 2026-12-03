import pytest
from fake_game import FakeGame
from tyg.actuation.governor import Governor, Profile
from tyg.perception.phase import Phase
from tyg.play.agent import Agent, Limits, Pause
from tyg.play.policy import Baseline
from tyg.play.state import RunState


def make(game: FakeGame, state: RunState | None = None, **limits) -> Agent:
    st = state or RunState(day=game.day, target_paid=game.paid, bet_level=game.level, stakes=dict(game.stakes))
    events: list[dict] = []
    a = Agent(game, st, limits=Limits(**limits), log=events.append, clock=game.clock)
    a.events = events
    return a


# --- policy -------------------------------------------------------------------------------------------------------
def test_policy_picks_safest_rung_that_covers_the_rest():
    s = RunState(day=1, target_paid=100, bet_level=1)
    assert Baseline().bet_plan(s, 25).spot == "31 - 36 Six Line"   # owes 100, has 25: needs x3 -> six line (x5)
    assert Baseline().bet_plan(s, 60).spot == "Black"              # 60 more on x1 covers 40
    assert Baseline().bet_plan(s, 0).spot is None


def test_policy_goes_straight_when_nothing_covers_and_respects_cap():
    s = RunState(day=8, target_paid=500_000, bet_level=6, stakes={"31 Straight": 8_000})
    p = Baseline().bet_plan(s, 293_111)
    assert p.spot == "31 Straight" and p.clear == []


def test_policy_pays_when_cash_plus_stakes_cover():
    s = RunState(day=2, target_paid=200, stakes={"Black": 100})
    assert Baseline().pay_plan(s, 300) == (300, [])
    assert Baseline().pay_plan(s, 250) == (300, ["Black"])
    assert Baseline().pay_plan(s, 150) is None


def test_policy_level_up_whenever_affordable_once_a_day():
    s = RunState(bet_level=2)  # cap 500, costs 2 tokens
    assert Baseline().should_level_up(s, 400, 2)
    assert not Baseline().should_level_up(s, 600, 1)
    s.leveled_today = True
    assert not Baseline().should_level_up(s, 600, 5)


# --- closed loop on the fake game ------------------------------------------------------------------------------------
def test_wins_pays_and_clears_day_1():
    g = FakeGame([True, True, True])
    a = make(g, stop_after_days=1)
    assert a.run() == "1 day(s) cleared"
    assert a.state.day == 2 and a.state.target_paid == 200 and g.day == 2
    assert g.space_in_room == 0
    kinds = [e["kind"] for e in a.events]
    assert kinds.index("all_in") < kinds.index("spin") < kinds.index("spin_result") < kinds.index("pay")


def test_the_settlement_tv_is_recorded_once_per_spin():
    g = FakeGame([False, True, True])
    a = make(g, max_spins=3)
    a.run()
    assert len(g.tv_records) == a.spins == 3 and g.tv_records[0] == "d01_s001"
    # each spin result carries the effective multiplier (payout / stake) for the payout model
    res = [e for e in a.events if e["kind"] == "spin_result"]
    assert res[0]["mult"] == 0.0 and all(r["mult"] > 0 for r in res[1:]) and "mementos" in res[0]


def test_space_only_after_prompt_seen_twice_and_never_in_room():
    g = FakeGame([False, True, True])
    a = make(g, max_spins=3)
    a.run()
    presses = [x for x in g.actions if x[0] == "press"]
    assert presses and all(p[2] != str(Phase.ROOM) for p in presses)
    assert g.space_in_room == 0


def test_losing_every_spin_ends_the_run_cleanly():
    g = FakeGame([False, False, False])
    a = make(g)
    assert a.run() == "run ended (CUT! screen)"
    assert a.spins == 3 and g.spins_left == 0


def test_unhandled_phase_pauses():
    g = FakeGame([])
    g.phase = Phase.OPTIONS
    with pytest.raises(Pause, match="no handler"):
        make(g).run()


def test_free_cursor_in_room_times_out_as_stuck():
    g = FakeGame([])
    g.locked = False
    with pytest.raises(Pause, match="no progress"):
        make(g, stuck_s=5).run()


def test_level_up_tracked_from_token_change():
    g = FakeGame([True], cash=600, tokens=3, day=3, paid=500, level=1)  # owes 1,500: bets instead of paying
    a = make(g, max_spins=1)
    a.run()
    assert a.state.bet_level == 2 and g.level == 2 and a.state.leveled_today


def test_state_persists(tmp_path):
    g = FakeGame([True, True, True])
    a = make(g, stop_after_days=1)
    a.state_path = tmp_path / "state.json"
    a.run()
    assert RunState.load(a.state_path).day == 2


# --- governor -----------------------------------------------------------------------------------------------------
def test_governor_waits_only_for_what_is_missing():
    t = [0.0]
    slept = []

    def sleep(s):
        slept.append(round(s, 3))
        t[0] += s

    g = Governor(Profile(250, {"bet": 500, "other": 300}, 4, 6, 150), clock=lambda: t[0], sleep=sleep)
    g.screen_settled()
    t[0] += 0.1
    g.react()
    assert slept == [0.15]
    g.think("bet")  # 250 + 500 ms after settle, 250 already passed
    assert slept[-1] == 0.5
    g.pace("click")
    g.pace("click")
    assert slept[-1] == 0.25  # 4 clicks/s


def test_static_monitor_after_pass_is_not_taken_for_the_room():
    g = FakeGame([True, True])
    g.static_frames = 30  # ~1.5 s of a room-looking screen before the settlement monitor appears
    a = make(g, max_spins=2)
    a.run()
    assert g.acted_in_static == 0 and a.spins == 2
    assert sum(1 for x in g.actions if x[0] == "press" and x[3] == "confirm") == 2


def test_hud_waits_for_counters_to_settle():
    g = FakeGame([True], cash=600, tokens=3, day=3, paid=500, level=1)
    real = g.observe
    lag = {"n": 0}

    def laggy():  # after the Level Up click the token counter shows the old value for a few frames
        o = real()
        if g.leveled and lag["n"] < 6 and o.tokens is not None:
            lag["n"] += 1
            o.tokens += 1
        return o

    g.observe = laggy
    a = make(g, max_spins=1)
    a.run()
    assert a.state.bet_level == 2


def test_buys_balls_with_spare_tokens_once_per_basket():
    g = FakeGame([False], cash=25, tokens=6)
    g.baskets["Market Ball R"] = ("Ring for Reroll?", 0)  # not a ball: must not be clicked
    a = make(g, max_spins=1)
    a.run()
    assert g.balls == 2 and a.state.balls == 2 and g.tokens == 3  # ball (2), then Level Up (1)
    assert ("click", "Market Ball R") not in g.actions
    buys = [e for e in a.events if e["kind"] == "buy"]
    assert [b["ok"] for b in buys] == [True, False]


def test_showdown_lever_is_clicked_once_with_free_cursor():
    g = FakeGame([True], cash=25)
    g.phase = Phase.SHOWDOWN
    a = make(g, max_spins=1)
    a.run()
    clicks = [x for x in g.actions if x[0] == "pointer_click"]
    assert len(clicks) == 1 and clicks[0][3] == str(Phase.SHOWDOWN)


def test_death_pocket_goes_on_green_and_unknown_convert_pauses():
    g = FakeGame([True], cash=25)
    g.phase = Phase.CONVERT
    a = make(g, max_spins=1)
    a.run()
    assert g.death_pocket == (1209.0, 820.0)
    g2 = FakeGame([])
    g2.phase, g2.convert = Phase.CONVERT, None
    with pytest.raises(Pause, match="unknown kind"):
        make(g2).run()


def test_locked_stakes_are_kept_and_bet_around():
    g = FakeGame([False], cash=738, tokens=0, day=4, paid=2000, level=2, stakes={"Black": 50})
    g.no_remove = True
    a = make(g, max_spins=1)
    a.run()
    assert a.state.no_remove_day == 4 and a.spins == 1
    kinds = [e["kind"] for e in a.events]
    assert "stakes_locked" in kinds and "spin" in kinds


def test_panel_total_overrides_the_default_target_table():
    g = FakeGame([True], cash=25, day=4, paid=2000, level=1)
    g.totals = {4: 10_000}          # run-specific target (FACTS V56); the default table says 8,000
    g.cash = 7_000                  # covers the 6,000 owed under the table, not the 8,000 really owed
    g.outcomes = [False]
    a = make(g, max_spins=1)
    a.run()
    assert a.state.target_total == 10_000
    assert not any(e["kind"] == "pay" for e in a.events)  # it must not pay as if 8,000 were the total


def test_unhoverable_old_stake_is_left_and_play_continues():
    g = FakeGame([False], cash=738, tokens=0, day=4, paid=2000, level=2, stakes={"Black": 50})
    g.unhoverable = {"Black"}
    a = make(g, max_spins=1)
    a.run()
    kinds = [e["kind"] for e in a.events]
    assert "all_out_skipped" in kinds and a.spins == 1


def test_squeeze_pays_all_but_one_step_then_bets_one_chip():
    from tyg.decision.day_planner import Action

    class Squeeze:
        def decide(self, *args, **kw):
            return Action("squeeze")

    g = FakeGame([False, False, False], cash=400, tokens=0, day=2, paid=200)  # owes 300 of 500, 3 spins
    a = make(g, max_spins=1)
    a.secure_early_days = None  # the squeeze itself (it still applies from day 6, when early paying stops)
    a.planner = Squeeze()
    a.run()
    kinds = [e["kind"] for e in a.events]
    assert "squeeze" in kinds and "one_chip" in kinds and a.spins == 1
    sq = next(e for e in a.events if e["kind"] == "squeeze")
    assert 0 < sq["remaining"] <= 500 // 12      # the day is still open
    assert g.day == 2                            # not ended by the squeeze


def test_planner_decision_is_logged_with_alternatives():
    g = FakeGame([True], cash=25, tokens=0)
    a = make(g, max_spins=1)
    a.run()
    d = next(e for e in a.events if e["kind"] == "decision")
    assert d["alternatives"] and d["owed"] == 100


def test_microphone_offer_takes_the_best_known_card_once_a_day():
    from tyg.perception.offers import CARD_CLICK

    g = FakeGame([True, True, True], cash=25, day=2, paid=200)  # offers start on day 2 (V25)
    g.mic = True
    a = make(g, max_spins=1)
    a.run()
    assert ("mic_click",) in g.actions
    assert g.offer_click == CARD_CLICK[1]                  # SMALL COLLECTION over SALESMAN; unknown never taken
    assert a.state.ball_slots == 4 and a.state.offers_taken == ["SMALL COLLECTION"]
    assert a.state.offer_day == 2


def test_offer_with_nothing_known_answers_later():
    from tyg.perception.offers import LATER_CLICK, CardRead

    g = FakeGame([True], cash=25, day=2, paid=200)
    g.mic = True
    g.offer_cards = [CardRead(None, 0.5, 0.0), CardRead("DYNAMITE", 0.9, 0.3), CardRead(None, 0.6, 0.0)]
    a = make(g, max_spins=1)
    a.run()
    assert g.offer_click == LATER_CLICK


def test_offer_icons_need_all_cards_landed():
    import numpy as np
    from tyg.perception.offers import cards_ready

    blank = np.full((1080, 1920, 3), 40, np.uint8)
    assert not cards_ready(blank)


def test_soft_lock_without_money_ends_the_run():
    g = FakeGame([], cash=0, tokens=0, day=2, paid=200, tray=(0, 0))
    a = make(g)
    assert a.run() == "run ended (CUT! screen)"
    assert ("end_run",) in g.actions


def test_one_chip_bet_selects_the_chip_when_none_is_selected():
    from tyg.decision.day_planner import Action

    class Skip:
        def decide(self, *a, **k):
            return Action("skip")

    g = FakeGame([False], cash=50, tokens=0, day=2, paid=200)
    a = make(g, max_spins=1)
    a.planner = Skip()
    a.run()
    assert ("chip_select",) in g.actions and any(e["kind"] == "one_chip" for e in a.events)


def test_level_up_counts_any_token_drop_as_success():
    g = FakeGame([True], cash=600, tokens=5, day=3, paid=500, level=1)
    real = g.hover_do

    def costly(label, view, action, hold_ms=40.0, **kw):  # Showdown modifier: upgrade costs +2 tokens
        if label == "Upgrade Bet Limit" and not g.leveled and g.tokens >= g.level + 2:
            g.tokens -= g.level + 2
            g.level += 1
            g.leveled = True
            g.actions.append((action, label))
            return True
        return real(label, view, action, hold_ms, **kw)

    g.hover_do = costly
    a = make(g, max_spins=1)
    a.run()
    assert a.state.bet_level == 2


def test_lever_retries_with_a_chip_on_a_fresh_spot_when_the_played_spot_is_locked():
    from tyg.decision.day_planner import Action

    class Skip:
        def decide(self, *a, **k):
            return Action("skip")

    g = FakeGame([False], cash=50, tokens=0, day=10, paid=10_000_000, stakes={"Black": 1})
    g.dead_spots = {"Black"}
    g.chip_selected = True
    a = make(g, max_spins=1)
    a.planner = Skip()
    a.run()
    assert any(e["kind"] == "lever_retry" and e["spot"] == "3rd Dozen" for e in a.events)
    assert any(e["kind"] == "spin" for e in a.events)


def test_bet_limit_levels_from_offers_and_fast_forward():
    from tyg.perception.offers import LEVELS
    from tyg.play.state import RunState

    assert LEVELS["INVESTMENT"] == 2 and LEVELS["PILE UP"] == 1
    s = RunState(day=3, bet_level=4)
    s.offers_taken.append("FAST FORWARD")
    s.new_day()
    assert s.bet_level == 5 and s.day_spins == 2


def test_a_missed_microphone_click_is_retried_on_a_later_turn():
    g = FakeGame([False, False, False], cash=300, tokens=0, day=2, paid=200)
    g.mic, g.mic_misses = True, 1
    a = make(g, max_spins=3)
    a.run()
    assert g.actions.count(("mic_click",)) == 2
    assert any(e["kind"] == "offer" for e in a.events)


def test_no_microphone_search_on_day_one():
    g = FakeGame([False], cash=25, tokens=0, day=1, paid=100)
    g.mic = True
    a = make(g, max_spins=1)
    a.run()
    assert ("mic_click",) not in g.actions


def test_a_lost_bet_is_relaunched_once_and_can_still_win():
    from tyg.decision.day_planner import OPTIONS_31, Action

    class AllInStraight:
        def decide(self, *a, **k):
            return Action("bet", OPTIONS_31[-1], 100)

    g = FakeGame([False], cash=500, tokens=0, day=3, paid=500)
    g.relaunch_charges, g.relaunch_outcomes = 1, [True]
    a = make(g, max_spins=1)
    a.planner = AllInStraight()
    a.run()
    assert g.actions.count(("relaunch",)) == 1
    assert [e["won"] for e in a.events if e["kind"] == "spin_result"] == [True]


def test_one_chip_spins_are_not_relaunched():
    from tyg.decision.day_planner import Action

    class Chip:
        def decide(self, *a, **k):
            return Action("chip")

    g = FakeGame([False], cash=50, tokens=0, day=3, paid=500)
    g.relaunch_charges, g.chip_selected = 1, True
    a = make(g, max_spins=1)
    a.planner = Chip()
    a.run()
    assert ("relaunch",) not in g.actions
    assert any(e["kind"] == "one_chip" and e["spot"] == "31 Straight" for e in a.events)


def test_pause_menu_is_resumed_and_a_fresh_run_starts_from_the_main_menu():
    from tyg.perception.phase import Phase

    g = FakeGame([True], cash=25)
    g.phase = Phase.PAUSED
    a = make(g, max_spins=1)
    a.run()
    assert any(e["kind"] == "menu" and e["click"] == "resume" for e in a.events)

    g = FakeGame([True], cash=25)
    g.phase = Phase.MENU
    a = make(g, max_spins=1)
    a.run()
    assert [e["click"] for e in a.events if e["kind"] == "menu"] == ["new_run", "roll_camera"]
    assert any(e["kind"] == "spin" for e in a.events)


def test_main_menu_during_a_run_pauses_instead_of_starting_a_new_one():
    from tyg.perception.phase import Phase

    g = FakeGame([True], cash=500, day=3, paid=500)
    g.phase = Phase.MENU
    a = make(g, max_spins=1)
    a.state.day = 3
    with pytest.raises(Pause, match="not starting a new run"):
        a.run()
    assert not any(e["kind"] == "menu" for e in a.events)


def test_market_walk_is_skipped_when_the_cashback_is_small():
    g = FakeGame([True, True, True], cash=1_000_000, tokens=0, day=6, paid=30_000)
    a = make(g, max_spins=3)
    a.run()
    skipped = [e for e in a.events if e["kind"] == "market_skipped"]
    assert skipped  # 10 % of 30K per spin is far below 5 % of 1M
    assert a.events[0]["kind"] != "market_skipped"  # the first turn of the day still reads the panel


def test_market_walk_happens_when_the_cashback_matters():
    g = FakeGame([False, False, False], cash=40, tokens=0, day=2, paid=200)
    a = make(g, max_spins=3)
    a.run()
    assert not any(e["kind"] == "market_skipped" for e in a.events)


def test_a_paid_amount_below_the_tracked_one_is_a_misread():
    from tyg.perception.target_panel import PanelReading

    g = FakeGame([True], cash=500, day=9, paid=2_000_000)
    a = make(g, max_spins=1)
    a.state.day, a.state.target_paid = 9, 2_000_000
    a._sync_panel(PanelReading(True, spins=3, day=9, paid=254, total=10_000_000))
    assert a.state.target_paid == 2_000_000 and a.state.remaining == 8_000_000
    assert any(e["kind"] == "panel_rejected" for e in a.events)


def test_unseen_extra_spins_are_played_when_the_game_keeps_waiting():
    # run29 day 1: three spins lost, Health Insurance added 2 spins, but the panel was not found
    g = FakeGame([False, False, False, True], cash=10, tokens=0, day=1, paid=100, spins=5)
    g.panel_found = False
    a = make(g, max_spins=4)
    a.run()
    assert any(e["kind"] == "assume_extra_spin" for e in a.events)
    assert sum(1 for e in a.events if e["kind"] == "spin") == 4


def test_mementos_are_surveyed_once_a_day_and_the_best_affordable_one_is_bought():
    g = FakeGame([True], cash=300, tokens=4, day=2, paid=200)
    g.cages = {"Market Memento 1": ("CHATTERING TEETH", 2), "Market Memento 2": ("MOUSE TRAP", 3),
               "Market Memento 3": ("SEALED CONTRACT", 2)}
    g.bought = []
    g.baskets = {}
    a = make(g, max_spins=1)
    a.state.balls = 1  # Sealed Contract needs 3 balls: worth less now, Mouse Trap first
    a.run()
    assert g.bought == ["MOUSE TRAP"]                      # 4 tokens: Mouse Trap (3) leaves 1, nothing else fits
    assert a.state.mementos == ["MOUSE TRAP"]
    shop = next(e for e in a.events if e["kind"] == "market_mementos")
    assert set(shop["seen"].values()) == {"CHATTERING TEETH", "MOUSE TRAP", "SEALED CONTRACT"}


def test_owned_mouse_trap_raises_the_multiplier_the_planner_uses():
    from tyg.decision.mementos import Ctx, bet_bonus

    assert bet_bonus(["MOUSE TRAP"], "Black", Ctx()) == (5, 1.0)
    assert bet_bonus(["MATCHBOX", "MOUSE TRAP"], "31 Straight", Ctx(mementos=2)) == (5 + 2 * 3, 1.0)
    assert bet_bonus(["EMPTY FRAME"], "Black", Ctx()) == (0, 2.0)
    assert bet_bonus(["EMPTY FRAME"], "31 Straight", Ctx()) == (0, 1.0)


def test_level_up_comes_before_balls_when_tokens_cover_only_one():
    # Token simulator 2026-12-03: the Bet Limit first, balls with what is left.
    g = FakeGame([True], cash=600, tokens=3, day=3, paid=500, level=3, tray=(10, 0))
    a = make(g, max_spins=1)
    a.state.balls = 1
    a.run()
    assert a.state.bet_level == 4 and g.level == 4      # 3 tokens went to the Level Up ...
    assert a.state.balls == 1                           # ... none left for a ball (2-3 tokens)


def test_offer_values_put_bet_limit_levels_above_ball_slots():
    from tyg.perception.offers import CardRead, choose

    cards = [CardRead("COLLECTOR", 0.9, 0.3), CardRead("PILE UP", 0.9, 0.3), CardRead("SMALL COLLECTION", 0.9, 0.3)]
    assert choose(cards) == 1
    cards = [CardRead("SMALL COLLECTION", 0.9, 0.3), CardRead("INVESTMENT", 0.9, 0.3), CardRead("GOLDEN EGG", 0.9, 0.3)]
    assert choose(cards) == 1


def test_secure_early_pays_the_target_at_once_on_the_chosen_days():
    g = FakeGame([True, True, True], cash=2_000, tokens=0, day=2, paid=200)   # owes 300 with 2,000 in hand
    a = make(g, stop_after_days=1)
    a.secure_early_days = (1, 99)
    a.run()
    assert g.day == 3 and a.spins == 0                    # paid before any spin: 3 unused spins = 9 tokens
    assert all(e["action"] == "secure" for e in a.events if e["kind"] == "decision")


def test_secure_early_is_on_for_days_1_to_5_by_default():
    assert make(FakeGame([True])).secure_early_days == (1, 5)


def test_locked_spot_from_the_previous_spin_is_replanned_not_paused():
    # run33 day 10: Showdown "bet spots played on the previous spin become locked" greyed out 31 (no tooltip); the
    # agent aimed at 31 Straight again and paused. Now it marks the lock and plans without that spot.
    g = FakeGame([False], cash=14_000_000, tokens=0, day=10, paid=10_000_000, level=12)
    g.unhoverable = {"31 Straight"}
    st = RunState(day=10, target_paid=10_000_000, bet_level=12, played_last=["31 Straight"], loss_streak=3, balls=5)
    a = make(g, st, max_spins=1)
    a.secure_early_days = None
    a.run()
    assert any(e["kind"] == "spot_locked" and e["label"] == "31 Straight" for e in a.events)
    assert a.state.lock_day == 10
    later = [e for e in a.events if e["kind"] == "decision" and e.get("locked")]
    assert later and "31 Straight" not in later[0]["action"]
    spin = next(e for e in a.events if e["kind"] == "spin")
    assert spin["staked"] > 0 and "31 Straight" not in a.state.played_last


@pytest.mark.parametrize("panel", [False, True])
def test_paying_day_10_wins_the_campaign_and_stops(panel):
    # run 36: day 10 was "10M / 50M" but the reader rejected 50M, so the agent planned for 75M; PAY took 40M, the
    # elevator opened (HUD still up, PAY gone) and the agent paused. Now: campaign won, stop, touch nothing more.
    g = FakeGame([], cash=73_000_000, tokens=0, day=10, paid=10_000_000, level=11, spins=0)
    g.totals = {10: 50_000_000}
    g.panel_found = panel
    st = RunState(day=10, target_paid=10_000_000, bet_level=11, spins_used=3, leveled_today=True)
    a = make(g, st)
    assert a.run() == "campaign won: day 10 cleared"
    assert g.won and 50_000_000 <= g.paid < 55_000_000  # ~40M paid, not the 65M the agent may have believed owed
    assert a.state.campaign_won and a.state.day == 10 and a.days_cleared == 1
    n = len(g.actions)
    assert make(g, a.state).run().startswith("campaign won: Endless not enabled") and len(g.actions) == n


def test_vent_is_kicked_once_on_day_1_and_its_tool_remembered():
    g = FakeGame([True, True, True])
    g.vent_contents = "SAW"
    a = make(g, stop_after_days=1)
    a.run()
    assert g.vent_kicks == 1 and g.vent_trips == 1
    assert a.state.vent_kicked and a.state.vent_tool == "SAW" and a.state.tools_used == []
    assert any(e["kind"] == "vent_scout" and e["tool"] == "SAW" for e in a.events)
    # the position on the table spot is checked once a day, before anything else in the room
    assert g.spot_checks == 1 and a.state.spot_day == 1


def test_nothing_owed_but_day_still_on_reads_the_panel_instead_of_paying_ahead():
    # run41 day 4 ended unnoticed; with "owed 0" the agent clicked PAY into day 5's target four times
    g = FakeGame([], cash=40_000, tokens=0, day=5, paid=10_456, level=6)
    st = RunState(day=4, target_paid=10_456, bet_level=6, spins_used=2, leveled_today=True, vent_kicked=True,
                  vent_tool="EMPTY", spot_day=4, offer_day=4, shop_day=4, cashback_at=[4, 2])
    a = make(g, st)
    a.secure_early_days = None
    a.room_turn()
    assert a.state.day == 5 and g.paid == 10_456  # moved on, paid nothing ahead
    assert not any(e["kind"] in ("pay", "target_raised") for e in a.events)


def test_overcounted_payment_is_corrected_from_the_panel():
    # run47 day 1: tracked 204 paid, panel 195 / 200, 0 spins: "nothing owed" looped until the watchdog
    g = FakeGame([], cash=444, tokens=3, day=1, paid=195, level=2, spins=0)
    st = RunState(day=1, target_paid=204, bet_level=2, spins_used=3, leveled_today=True, vent_kicked=True,
                  vent_tool="EMPTY", spot_day=1, shop_day=1)
    a = make(g, st, stop_after_days=1)
    a.secure_early_days = None
    assert a.run() == "1 day(s) cleared"
    fix = next(e for e in a.events if e["kind"] == "paid_corrected")
    assert fix["tracked"] == 204 and fix["now"] == 195
    assert g.day == 2


def test_a_higher_cap_is_used_today_only():
    # run47 day 7: the Showdown's 2 random Death Pockets made the real cap x4 (Raven Skull); by day 10 they were gone
    g = FakeGame([True], cash=1_000_000, tokens=0, day=7, paid=150_000, level=8)
    st = RunState(day=7, target_paid=150_000, bet_level=8, mementos=["RAVEN SKULL"], death_pockets=1)
    a = make(g, st)
    g.level = 8 + 3  # what the game really allows today
    a._all_in("Black", 1_000_000, 0)
    adj = next(e for e in a.events if e["kind"] == "cap_adjusted")
    assert adj["levels"] == 2 and a.state.cap == 250 * 2 ** 10
    assert a.state.death_pockets == 1  # not made permanent
    a.state.new_day()
    assert a.state.cap == 250 * 2 ** 8  # tomorrow starts from the tracked levels again


def test_a_lower_cap_is_used_for_the_rest_of_the_day():
    # run47 day 10: x0.25 at the first All In, then Raven Skull broke after the first payout (V94)
    g = FakeGame([True], cash=70_000_000, tokens=0, day=10, paid=10_000_000, level=12)
    st = RunState(day=10, target_paid=10_000_000, bet_level=11, mementos=["RAVEN SKULL"], death_pockets=3)
    a = make(g, st)
    a._all_in("31 Straight", 70_000_000, 0)
    assert a.state.death_pockets == 3
    assert a.state.level_adj == -2 and a.state.cap == 250 * 2 ** (11 + 3 - 2 - 1)


def test_a_padlocked_bet_limit_machine_is_skipped_for_the_day():
    # run47 day 10: the Showdown padlocked the upgrade; no tooltip, the agent paused
    g = FakeGame([True], cash=70_000_000, tokens=17, day=10, paid=10_000_000, level=11)
    g.unhoverable = {"Upgrade Bet Limit"}
    st = RunState(day=10, target_paid=10_000_000, bet_level=11, vent_kicked=True, vent_tool="EMPTY", spot_day=10,
                  offer_day=10, shop_day=10)
    a = make(g, st, max_spins=1)
    a.secure_early_days = None
    a.run()
    lv = next(e for e in a.events if e["kind"] == "level_up")
    assert not lv["ok"] and a.state.leveled_today and a.spins == 1


def test_a_panel_read_never_moves_the_day_backwards():
    g = FakeGame([], day=2, paid=200)
    a = make(g, RunState(day=2, target_paid=200))
    from tyg.perception.target_panel import PanelReading

    a._sync_panel(PanelReading(True, spins=3, day=1, paid=None, total=None))
    assert a.state.day == 2 and any(e["kind"] == "panel_rejected" and e["field"] == "day" for e in a.events)


def _last_spin_short(day: int, insurance: bool) -> tuple[FakeGame, Agent]:
    # one spin left, 1,000 in hand, 30,000 owed: the day is lost unless this spin (or more spins) wins
    g = FakeGame([False, False, False], cash=1_000, tokens=0, day=day, paid=0, level=5, spins=1)
    g.vent_contents, g.vent_open = "SAW", True
    st = RunState(day=day, target_paid=0, bet_level=5, spins_used=2, leveled_today=True, vent_kicked=True,
                  vent_tool="SAW", insurance_used=insurance, offer_day=day, shop_day=day)
    a = make(g, st, max_spins=1)
    a.secure_early_days = None
    return g, a


def test_saw_is_used_on_the_last_spin_when_insurance_is_gone():
    g, a = _last_spin_short(day=5, insurance=True)
    a.run()
    assert a.state.tools_used == ["SAW"] and g.vent_contents is None
    use = next(e for e in a.events if e["kind"] == "tool_use")
    assert use["used"] and use["result"] == "SAW:USED"
    spin = next(e for e in a.events if e["kind"] == "decision")
    assert spin["spins_left"] == 3  # 1 + the Saw's 2
    # the turn ended after the use; the panel cut-scene's CONTINUE was pressed before any bet
    kinds = [e["kind"] for e in a.events]
    assert kinds.index("tool_use") < kinds.index("decision")
    assert any(x[0] == "press" and x[3] == "continue" for x in g.actions)


def test_saw_waits_while_health_insurance_can_still_save_the_day():
    g, a = _last_spin_short(day=5, insurance=False)
    a.run()
    assert a.state.tools_used == [] and g.vent_trips == 0


def test_saw_is_used_on_late_days_even_with_insurance_left():
    g, a = _last_spin_short(day=8, insurance=False)
    a.run()
    assert a.state.tools_used == ["SAW"]


def test_scissors_cancel_the_day_10_showdown_at_the_start_of_the_day():
    g = FakeGame([True], cash=60_000_000, tokens=0, day=10, paid=10_000_000, level=11)
    g.vent_contents, g.vent_open = "SCISSORS", True
    st = RunState(day=10, target_paid=10_000_000, bet_level=11, leveled_today=True, vent_kicked=True,
                  vent_tool="SCISSORS", offer_day=10, shop_day=10)
    a = make(g, st, max_spins=1)
    a.run()
    assert a.state.tools_used == ["SCISSORS"]
    kinds = [e["kind"] for e in a.events]
    assert kinds.index("tool_use") < kinds.index("decision")


def test_panel_showing_spins_after_zero_marks_health_insurance_used():
    g = FakeGame([], cash=100, tokens=0, day=3, paid=500, level=3, spins=2)
    st = RunState(day=3, target_paid=500, bet_level=3, spins_used=3, vent_kicked=True, vent_tool="EMPTY")
    a = make(g, st)
    a._sync_panel(g.read_panel())
    assert a.state.insurance_used and a.state.spins_left == 2


def test_with_endless_on_the_day_10_win_enters_endless_and_plays_on():
    g = FakeGame([True, True], cash=73_000_000, tokens=0, day=10, paid=10_000_000, level=11, spins=0)
    g.totals = {10: 50_000_000, 11: 300_000_000}
    st = RunState(day=10, target_paid=10_000_000, bet_level=11, spins_used=3, leveled_today=True)
    a = make(g, st, max_spins=1)
    a.endless = True
    a.run()
    kinds = [e["kind"] for e in a.events]
    assert kinds.index("campaign_won") < kinds.index("endless_entered") < kinds.index("spin")
    assert a.state.day == 11 and a.state.campaign_won and a.state.target_total == 300_000_000


def test_a_missing_collar_pauses_instead_of_wandering():
    g = FakeGame([], cash=73_000_000, tokens=0, day=10, paid=10_000_000, level=11, spins=0)
    g.totals = {10: 50_000_000}
    g.endless_ok = False
    a = make(g, RunState(day=10, target_paid=10_000_000, bet_level=11, spins_used=3, leveled_today=True))
    a.endless = True
    with pytest.raises(Pause, match="collar"):
        a.run()


def test_endless_days_are_played_like_normal_days():
    # day 11 (after the elevator and the chain, V89): paying clears the day and goes on, no "campaign won" stop
    g = FakeGame([], cash=400_000_000, tokens=0, day=11, paid=75_000_000, level=14)
    g.totals = {11: 300_000_000, 12: 1_800_000_000}
    st = RunState(day=11, target_paid=75_000_000, target_total_override=300_000_000, bet_level=14,
                  campaign_won=True, vent_kicked=True, vent_tool="EMPTY")
    a = make(g, st)
    a._pay(225_000_000, [], 400_000_000)
    assert a.state.day == 12 and a.days_cleared == 1
    assert not any(e["kind"] == "campaign_won" for e in a.events)


def test_raven_skull_and_venom_drink_values():
    from tyg.decision.mementos import Ctx, worth

    assert worth("RAVEN SKULL", [], Ctx(death_pockets=0)) == 75
    assert worth("RAVEN SKULL", [], Ctx(death_pockets=1)) == 92
    assert worth("VENOM DRINK", [], Ctx()) == 0  # only a risk without Raven Skull
    assert worth("VENOM DRINK", ["RAVEN SKULL", "VENOM DRINK"], Ctx()) == 85  # again and again


def test_raven_skull_adds_a_bet_limit_level_per_death_pocket():
    s = RunState(bet_level=5, death_pockets=2)
    assert s.cap == 250 * 2 ** 4
    s.mementos.append("RAVEN SKULL")
    assert s.cap == 250 * 2 ** 6 and s.raven_levels == 2


def test_venom_drink_purchase_answers_the_pocket_choice_with_a_green_pocket():
    g = FakeGame([True], cash=50_000, tokens=10, day=5, paid=10_000, level=6)
    g.cages = {"Market Memento 1": ("VENOM DRINK", 3)}
    g.bought = []
    st = RunState(day=5, target_paid=10_000, bet_level=6, leveled_today=True, mementos=["RAVEN SKULL"],
                  death_pockets=1, vent_kicked=True, vent_tool="EMPTY", offer_day=5, spot_day=5)
    a = make(g, st, max_spins=1)
    a.secure_early_days = None
    a.run()
    assert g.bought == ["VENOM DRINK"] and g.death_pocket == (1209.0, 820.0)
    assert a.state.death_pockets == 2 and a.state.pending_choice is None
    dp = next(e for e in a.events if e["kind"] == "death_pocket")
    assert dp["source"] == "venom" and dp["screen"] == "venom"
    assert a.state.cap == 250 * 2 ** (6 - 1 + 2)


def test_all_in_logs_the_real_cap_against_the_tracked_one():
    g = FakeGame([True], cash=100_000, tokens=0, day=5, paid=10_000, level=6)
    a = make(g, RunState(day=5, target_paid=10_000, bet_level=6))
    a._all_in("Black", 100_000, 0)
    seen = next(e for e in a.events if e["kind"] == "cap_seen")
    assert seen["tracked"] == 8_000 and seen["ratio"] == 1.0


def test_panel_accepts_the_50m_day_10_target():
    from tyg.perception.target_panel import KNOWN_TOTALS

    assert {50_000_000, 75_000_000} <= KNOWN_TOTALS


def test_a_covered_spot_is_blocked_for_the_day_and_replanned():
    # run37 day 4: a locked chip on 31 covered the 31-32-34-35 corner's hover point; the agent paused. Now the spot
    # is left out for the day and the turn is planned again.
    g = FakeGame([False], cash=14_000_000, tokens=0, day=10, paid=10_000_000, level=12)
    st = RunState(day=10, target_paid=10_000_000, bet_level=12, loss_streak=3, balls=5, vent_kicked=True,
                  vent_tool="EMPTY")
    a = make(g, st, max_spins=1)
    a.secure_early_days = None
    g.unhoverable = {"31 Straight"}  # the planner's first pick here; not played on the previous spin
    a.run()
    blocked = [e for e in a.events if e["kind"] == "spot_blocked"]
    assert blocked and a.state.blocked_today == [blocked[0]["label"]]
    spin = next(e for e in a.events if e["kind"] == "spin")
    assert spin["staked"] > 0 and blocked[0]["label"] not in a.state.played_last


def test_a_day_that_does_not_end_after_paying_raises_the_target():
    # run38 day 4: Showdown "Target +25 %" made it 10,000; the panel was unread, the agent paid toward 8,000, then
    # believed it owed 0 and paused. Now it sees the day go on, raises the target and pays the rest.
    g = FakeGame([], cash=7_000, tokens=0, day=4, paid=2_000, level=5)
    g.totals = {4: 10_000}
    st = RunState(day=4, target_paid=2_000, bet_level=5)
    a = make(g, st)
    a._pay(6_000, [], 7_000)  # all its cash: 9,000 of the real 10,000 paid, the day goes on
    assert g.day == 4 and a.state.day == 4 and a.days_cleared == 0
    raised = next(e for e in a.events if e["kind"] == "target_raised")
    assert raised["tracked"] == 8_000 and raised["now"] == 10_000
    assert 0 < a.state.remaining < 2_000


def test_pay_clicks_only_what_is_owed():
    # run39: holding PAY paid all the cash (250 with 100 owed on day 1, 93,000 with 22,000 owed on day 5)
    g = FakeGame([], cash=97_600, tokens=0, day=5, paid=8_000, level=7)
    a = make(g, RunState(day=5, target_paid=8_000, bet_level=7))
    a._pay(22_000, [], 97_600)
    assert 22_000 <= 97_600 - g.cash < 22_000 + 2_500  # at most one step (30,000 / 12) over
    assert a.state.day == 6


def test_a_late_camera_move_still_counts_as_the_day_ended():
    # run38 day 5: the day ended but the camera left a few seconds late; PAY is gone by the check
    g = FakeGame([], cash=28_000, tokens=0, day=5, paid=11_000, level=7)
    g.instant_day_end = False
    a = make(g, RunState(day=5, target_paid=11_000, bet_level=7))
    a._pay(19_000, [], 28_000)
    assert g.day_over and a.state.day == 6 and a.days_cleared == 1
    assert not any(e["kind"] == "target_raised" for e in a.events)


def test_planner_leaves_excluded_spots_out_today_only():
    from tyg.decision.day_planner import Day, Planner

    p = Planner(allin_only=True, grid=60)
    today = Day(owed=65e6, spins=2, balls=5, cap=512_000, cashback=1e6, death=1)
    a = p.decide(14e6, today, exclude=frozenset({"31 Straight"}))
    assert a.option is None or a.option.label != "31 Straight"
    assert all("31 Straight" not in d for d, _ in a.alternatives)
    assert p._exclude == frozenset()


def test_after_a_win_only_the_main_bet_is_still_tracked():
    # run34 day 3: All Out on a 10 left on 31 Straight was skipped, the All In on the Corner won; the 10 was lost in
    # the game but stayed in the agent's books until All Out "returned nothing" on day 4 and it paused.
    g = FakeGame([], cash=2_430, day=3, paid=500)
    a = make(g)
    a.state.stakes = {"31 Straight": 10, "31 32 34 35 Corner": 135}
    a._cash_before_spin, a._in_spin = 0, True
    a._finish_spin()
    assert a.state.stakes == {"31 32 34 35 Corner": 135}
    assert any(e["kind"] == "stakes_dropped" and e["dropped"] == ["31 Straight"] for e in a.events)


def test_all_out_on_a_stake_that_is_gone_does_not_pause_on_a_no_remove_day():
    g = FakeGame([], cash=4_460, day=4, paid=2_000)
    a = make(g)
    a.state.no_remove_day = 4
    a.state.stakes = {"31 Straight": 10, "Black": 1_115}
    assert a._all_out("31 Straight", 4_460) == 4_460
    assert "31 Straight" not in a.state.stakes
    assert any(e["kind"] == "stake_gone" for e in a.events)
