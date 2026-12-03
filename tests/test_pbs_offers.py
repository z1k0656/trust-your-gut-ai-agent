import pytest


def test_offer_icons_never_confidently_wrong():
    from eval.pbs.offers import evaluate, load_samples

    samples = load_samples()
    if len(samples) < 20:
        pytest.skip("labeled offer screens not available locally")
    right, wrong, unknown, n = evaluate(samples)
    assert wrong == 0
    assert right / n >= 0.75, f"{right}/{n}"


def test_offers_that_need_unhandled_screens_are_never_chosen():
    from tyg.perception.offers import OFFER_VALUE, CardRead, choose

    for title in ("SWITCH SIDES", "TRIDENT", "GOLD MINING", "PAINT JOB", "CHILI PEPPERS", "DYNAMITE"):
        assert OFFER_VALUE[title] <= 0
        assert choose([CardRead(title, 1.0, 1.0)] * 3) is None
