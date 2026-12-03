from tyg.decision.day_planner import OPTIONS_31, Day, Planner, outcome_dist

P = Planner()


def test_outcome_distribution_sums_to_one():
    for o in OPTIONS_31:
        for balls in (1, 3, 5):
            for death in (0, 1, 2):
                assert abs(sum(p for p, _ in outcome_dist(o, balls, death)) - 1.0) < 1e-9


def test_more_balls_and_higher_cap_never_hurt():
    base = Day(100, 3, 1, 250, 10, 0, 200 / 12)
    v1 = P.decide(25, base).value
    v3 = P.decide(25, Day(100, 3, 3, 250, 10, 0, 200 / 12)).value
    assert v3 > v1
    lo = P.decide(5320, Day(20000, 3, 3, 500, 1000, 1, 2500)).value
    hi = P.decide(5320, Day(20000, 3, 3, 2000, 1000, 1, 2500)).value
    assert hi > lo


def test_covered_target_with_spins_left_is_not_paid_off_at_once():
    a = P.decide(3000, Day(1500, 3, 3, 1000, 50, 0, 2000 / 12))
    vals = dict(a.alternatives)
    assert a.kind in ("squeeze", "bet")          # keep the day going: cashback and +EV multi-ball bets
    assert vals.get("squeeze", 0) >= vals.get("secure", 0)


def test_covered_target_on_the_last_turn_is_paid():
    a = P.decide(3000, Day(1500, 0, 3, 1000, 50, 0, 2000 / 12))
    assert a.kind == "secure"


def test_far_from_target_bets_bold_near_target_bets_safe():
    # far from the target with 1 ball: only a bold bet can make it
    far = P.decide(2000, Day(20000, 1, 1, 2000, 100, 0, 2500))
    assert far.kind == "bet" and far.option.mult >= 8
    # 2 spins and 3 balls: grow with Black first (85 % to double), then go bold (planned, not greedy)
    two = P.decide(2000, Day(20000, 2, 3, 2000, 100, 0, 2500))
    assert two.kind == "bet" and two.option.label == "Black"
    near = P.decide(1400, Day(1500, 3, 3, 1000, 50, 0, 2000 / 12))
    assert near.kind == "bet" and near.option.mult <= 2


def test_allin_only_planner_proposes_only_placeable_stakes():
    p = Planner(allin_only=True)
    a = p.decide(25, Day(100, 3, 3, 250, 10, 0, 200 / 12))
    assert a.kind != "bet" or a.stake == 25


def test_no_money_means_no_more_spins():
    a = P.decide(0, Day(300, 3, 3, 1000, 20, 0, 500 / 12))
    assert a.kind == "stuck" and a.value == 0.0


def test_ending_a_day_with_nothing_left_is_worth_less_than_keeping_some():
    tomorrow = Day(300, 3, 3, 1000, 20, 0, 500 / 12)
    v_keep = P.decide(150, Day(100, 0, 3, 500, 10, 0, 200 / 12), tomorrow).value
    v_zero = P.decide(100, Day(100, 0, 3, 500, 10, 0, 200 / 12), tomorrow).value
    assert v_keep > v_zero == P.today_weight  # today cleared, nothing left for tomorrow


def test_a_hopeless_tomorrow_still_values_clearing_today():
    # run23 day 9: 2.7M cash, 8M owed, 3 spins; tomorrow 65M more. Every bet was worth 0 and the agent gave up.
    p = Planner(allin_only=True, calibration={"31 Straight": (141, 54)})
    a = p.decide(2_698_177, Day(8e6, 3, 4, 64_000, 2e5, 1, 10e6 / 12), Day(65e6, 3, 4, 128_000, 1e6, 1, 75e6 / 12))
    assert a.kind == "bet" and a.option.label == "31 Straight" and a.value > 0


def test_measured_win_rates_replace_the_uniform_model():
    cal = {"31 Straight": (99, 36), "Black": (53, 42)}
    p = Planner(calibration=cal)
    a = p.decide(500, Day(5000, 3, 3, 500, 50, 0, 8000 / 12))
    assert a.kind == "bet" and a.option.label == "31 Straight"   # ~36 % at x35 beats everything
    few = Planner(calibration={"31 Straight": (5, 5)})              # too little data: ignored
    assert "31 Straight" not in few.calibration


def test_late_game_player_limit_is_x8_on_the_last_spin_and_half_before():
    d = Day(10_000, 3, 3, 1_000, 0, 0, 0, late_game=True)
    assert (d.cap_at(3), d.cap_at(2), d.cap_at(1)) == (500, 500, 8_000)
    assert Day(10_000, 3, 3, 1_000, 0).cap_at(1) == 1_000
    allin = Planner(allin_only=True)
    last = allin.decide(20_000, Day(30_000, 1, 3, 1_000, 0, 0, 0, late_game=True))
    assert last.kind == "bet" and last.stake == 8_000
    early = allin.decide(20_000, Day(30_000, 3, 3, 1_000, 0, 0, 0, late_game=True))
    assert early.kind != "bet" or early.stake == 500


def test_run_state_cap_now_follows_late_game_player():
    from tyg.play.state import RunState

    s = RunState(day=5, bet_level=4)
    assert s.cap_now == s.cap == 2_000
    s.offers_taken.append("LATE GAME PLAYER")
    assert s.cap_now == 1_000
    s.spins_used = 2
    assert s.cap_now == 16_000


def test_spins_per_day_follow_offers_and_the_panel():
    from tyg.play.state import RunState

    s = RunState(day=3)
    assert s.day_spins == 3 and s.spins_left == 3
    s.offers_taken.append("LONGER LIFE")
    assert s.day_spins == 4 and s.spins_left == 4
    s.spins_used = s.day_spins - 6  # the panel shows 6 spins left (Health Insurance +2 on a Longer Life day)
    assert s.spins_left == 6
