from pathlib import Path

import cv2
import pytest
from tyg.perception.wheel import relaunch_available, relaunch_dome, wheel_result

DATA = Path(__file__).resolve().parents[1] / "data"


def _img(rel):
    p = DATA / rel
    if not p.exists():
        pytest.skip("game shots not available locally")
    return cv2.imread(str(p))


def test_lost_spin_with_a_relaunch_charge():
    f = _img("shots/p1_spin1_button.png")
    assert wheel_result(f) == "lost"
    x, y = relaunch_dome(f)
    assert 1380 <= x <= 1470 and 330 <= y <= 410  # the dome in run 01 (half-res shot scaled up)


def test_won_after_relaunch_and_no_charge_left():
    for i in (1, 2, 3, 4):
        f = _img(f"shots/p1_relaunch_{i}.png")
        assert wheel_result(f) == "won" and not relaunch_available(f)


def test_bar_is_red_until_a_ball_hits_so_it_is_read_only_at_pass():
    # While the balls roll the bar already shows "not hit yet" (red): the agent reads it only once PASS shows.
    assert wheel_result(_img("shots/p1_spin1_t3.png")) in ("lost", None)
    assert wheel_result(_img("shots/p1_spin1_button.png")) == "lost"  # the same spin at PASS


def test_bar_found_where_the_camera_put_the_display_in_run_28():
    # 3x game speed build: the display sits ~50 px higher and further right than in run 01; the arm is retracted
    f = _img("runs/run28/frames/0163_phase_wheel.jpg")
    assert wheel_result(f) == "lost" and not relaunch_available(f)
