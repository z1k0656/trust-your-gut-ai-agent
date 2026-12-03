from tyg.decision.payout import DEFAULT, SLEEPING, launched_balls, normalize, possible_mults


def test_ball_factor_is_half_per_extra_ball():
    # plain straight 31 wins: 35, 52.5, 70 for 1-3 balls on it (runs 13-46)
    assert possible_mults(35.0, 0.0, 1.0, "31 Straight", [DEFAULT] * 3) == [35.0, 52.5, 70.0]


def test_sleeping_ball_multiplies_and_is_not_launched():
    # every x1.25 / x1.875 straight win had a Sleeping Ball in a slot
    assert possible_mults(35.0, 0.0, 1.0, "31 Straight", [DEFAULT, SLEEPING]) == [43.75]
    assert 65.625 in possible_mults(35.0, 0.0, 1.0, "31 Straight", [DEFAULT, DEFAULT, SLEEPING])


def test_evil_eye_counts_three_on_a_straight():
    assert 70.0 in possible_mults(35.0, 0.0, 1.0, "31 Straight", ["EVIL EYE BALL", DEFAULT])  # 3 hits
    assert 87.5 in possible_mults(35.0, 0.0, 1.0, "31 Straight", ["EVIL EYE BALL", DEFAULT])  # 4 hits


def test_highest_bet_bonus_comes_after_the_ball_factor():
    # Mouse Trap on Black paid 7, 7.5, 8 (run41): 1 x bf + 5
    got = possible_mults(1.0, 0.0, 1.0, "Black", [DEFAULT] * 5, post=5.0)
    assert {7.0, 7.5, 8.0} <= set(got) and 9.0 not in got


def test_spot_bonus_is_scaled_by_the_ball_factor():
    # Red Peppers (+16 here) on straight 31 with 2 hits: (35 + 16) x 1.5
    assert 76.5 in possible_mults(35.0, 16.0, 1.0, "31 Straight", [DEFAULT] * 2)


def test_spiky_ball_adds_to_black_only():
    assert 3.0 in possible_mults(1.0, 0.0, 1.0, "Black", ["SPIKY BALL"])
    assert possible_mults(35.0, 0.0, 1.0, "31 Straight", ["SPIKY BALL"]) == [35.0]


def test_launched_balls_fill_with_default_balls():
    assert launched_balls(["SPIKY BALL"], 3) == ["SPIKY BALL", DEFAULT, DEFAULT]


def test_misread_names_are_matched_to_known_balls():
    assert normalize("SLLLPI�B BALL") == SLEEPING
