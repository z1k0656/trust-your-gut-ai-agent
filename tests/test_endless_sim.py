import random

import sim.endless_sim as S


def test_targets_follow_the_measured_days_and_the_growth():
    c = S.Config(growth=36.0)
    assert S.target(11, c) == 300e6
    assert S.target(12, c) == 300e6 * 36  # 10.8B, run41's panel
    assert S.target(13, c) == 300e6 * 36 ** 2 * 1.5  # a Showdown day


def test_death_pockets_avoid_the_bet_and_the_third_dozen():
    b = S.BUILDS["death_engine"]
    dps = S.death_pockets(random.Random(1), 12, b)
    assert len(dps) == 12 and not dps & ({31} | set(range(25, 37)))


def test_biker_helmet_keeps_the_straight_alive_in_a_death_pocket_spin():
    helmet, bare = S.BUILDS["death_engine"], S.BUILDS["death_no_helmet"]
    dps = set(range(1, 25)) | {0, 37}  # nearly every miss lands in a Death Pocket
    for seed in range(30):
        r1 = S.spin(random.Random(seed), helmet, helmet.balls, [], False, 0, 0, dps)
        r2 = S.spin(random.Random(seed), bare, bare.balls, [], False, 0, 0, dps)
        assert not r1.killed
        assert r2.killed == (r2.dp_landings > 0)


def test_suspicious_mushrooms_double_per_death_pocket_landing():
    b = S.BUILDS["death_engine"]
    r = S.SpinResult(hits=1, spot_add=0.0, hb_add=5.0, gained=[])
    assert S.mult(b, r, b.balls, False, susp=3) == (35 + 5) * 8


def test_payout_matches_the_fitted_formula():
    b = S.BUILDS["current"]  # Mouse Trap + Empty Frame on 31: Empty Frame is outside only
    r = S.SpinResult(hits=2, spot_add=0.0, hb_add=5.0, gained=[])
    assert S.mult(b, r, b.balls, False) == 35 * 1.5 + 5


def test_raven_skull_raises_the_cap_and_a_build_without_engine_dies_on_day_12():
    days, _ = S.play(random.Random(0), S.BUILDS["current"], S.Config())
    assert days == 1  # day 11 paid from the start cash, day 12 (10.8B) out of reach
