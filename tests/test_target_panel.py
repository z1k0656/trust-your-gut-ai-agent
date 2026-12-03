import numpy as np
import pytest
from tyg.perception.target_panel import parse_amount


def test_parse_amount_suffixes():
    assert parse_amount("9,200") == 9200
    assert parse_amount("10K") == 10_000
    assert parse_amount("150K") == 150_000
    assert parse_amount("2M") == 2_000_000
    assert parse_amount("1.5M") == 1_500_000
    assert parse_amount("") is None


def test_target_mask_inverts_only_the_filled_part():
    from tyg.perception.target_panel import field_mask

    box = np.zeros((20, 40, 3), np.uint8)
    box[..., 1] = 40                       # empty bar: dark
    box[:, :20, 1] = 200                   # filled bar on the left (light)
    box[6:14, 5:8, 1] = 20                 # dark text on the fill
    box[6:14, 30:33, 1] = 230              # light text on the empty part
    m = field_mask(box, True)
    assert m[6:14, 5:8].all() and m[6:14, 30:33].all()
    assert not m[:, 10:18].any() and not m[:, 22:28].any()


def test_pbs_lcd_never_wrong_and_confident():
    from eval.pbs.lcd import evaluate, load_samples, ref_image

    samples = load_samples()
    if len(samples) < 40:
        pytest.skip("labeled panel crops not available locally")
    ok, n, rejected, wrong = evaluate(samples, ref_image())
    assert wrong == 0
    assert ok / n >= 0.45, f"{ok}/{n}"


def test_target_line_structure_rules():
    from tyg.perception.target_panel import _NUMBER, KNOWN_TOTALS

    assert all(_NUMBER.match(x) for x in ("9,200", "10K", "150K", "2M", "200", "2,000"))
    assert not any(_NUMBER.match(x) for x in ("92,00", "", "K", "1,0000", "10KK"))
    assert {200, 500, 2_000, 8_000, 10_000, 30_000, 150_000, 500_000, 2_000_000} <= KNOWN_TOTALS
