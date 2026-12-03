import pytest
from fakes import FakeWindow
from tyg.actuation.sendinput import InputDriver, InputRefused
from tyg.ops.killswitch import KillSwitch, KillSwitchTripped


def make(**kw):
    ks = KillSwitch(enable_hotkey=False, enable_corner=False)
    return InputDriver(FakeWindow(**kw), ks, dry_run=True), ks


@pytest.mark.parametrize("x,y", [(-1, 10), (10, -1), (1920, 10), (10, 1080), (5000, 5000)])
def test_points_outside_client_area_are_refused(x, y):
    drv, _ = make()
    for call in (lambda: drv.click(x, y), lambda: drv.move(x, y), lambda: drv.scroll(x, y, 1)):
        with pytest.raises(InputRefused):
            call()
    assert drv.log == []


def test_inside_points_map_to_screen_coordinates():
    drv, _ = make()
    drv.click(0, 0)
    drv.click(1919, 1079)
    moves = [e for e in drv.log if e.kind == "move"]
    assert (moves[0].detail["sx"], moves[0].detail["sy"]) == (100, 50)
    assert (moves[1].detail["sx"], moves[1].detail["sy"]) == (100 + 1919, 50 + 1079)


def test_points_in_killswitch_corner_guard_are_refused():
    from tyg.actuation.sendinput import CORNER_GUARD_PX
    from tyg.ops.window import Rect

    drv, _ = make(rect=Rect(0, 0, 1920, 1080))  # fullscreen: client origin == screen (0,0)
    for x, y in [(0, 0), (3, 3), (CORNER_GUARD_PX, CORNER_GUARD_PX)]:
        with pytest.raises(InputRefused, match="corner"):
            drv.click(x, y)
    drv.click(CORNER_GUARD_PX + 1, 0)
    drv.click(0, CORNER_GUARD_PX + 1)
    assert [e.kind for e in drv.log].count("click") == 2


def test_focus_guard_refuses_when_game_not_foreground():
    drv, _ = make(fg=False)
    with pytest.raises(InputRefused, match="foreground"):
        drv.click(10, 10)
    with pytest.raises(InputRefused, match="foreground"):
        drv.key("esc")


def test_refuses_when_window_gone():
    drv, _ = make(alive=False)
    with pytest.raises(InputRefused, match="no longer exists"):
        drv.click(10, 10)


def test_killswitch_blocks_all_input():
    drv, ks = make()
    ks.trip("test")
    for call in (lambda: drv.click(10, 10), lambda: drv.key("esc"), lambda: drv.move(5, 5)):
        with pytest.raises(KillSwitchTripped):
            call()


def test_look_and_click_here_need_locked_cursor():
    from tyg.ops.window import Rect

    ks = KillSwitch(enable_hotkey=False, enable_corner=False)
    rect = Rect(0, 0, 1920, 1080)
    unlocked = InputDriver(FakeWindow(rect=rect), ks, dry_run=True, clip_fn=lambda: (0, 0, 1920, 1080))
    for call in (lambda: unlocked.look(10, 0), lambda: unlocked.click_here()):
        with pytest.raises(InputRefused, match="locked"):
            call()
    at_corner = InputDriver(FakeWindow(rect=rect), ks, dry_run=True, clip_fn=lambda: (0, 0, 1, 1))
    with pytest.raises(InputRefused):
        at_corner.look(10, 0)
    locked = InputDriver(FakeWindow(rect=rect), ks, dry_run=True, clip_fn=lambda: (960, 540, 960, 540))
    locked.look(100, -20, duration_ms=50)
    locked.click_here()
    assert [e.kind for e in locked.log] == ["look", "click_here"]
    ks.trip("t")
    with pytest.raises(KillSwitchTripped):
        locked.look(1, 1)


def test_unknown_key_rejected():
    drv, _ = make()
    with pytest.raises(ValueError):
        drv.key("definitely-not-a-key")
