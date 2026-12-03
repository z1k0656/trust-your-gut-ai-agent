import ctypes
import threading
import time

import pytest
from fakes import FakeWindow
from tyg.actuation.sendinput import INPUT, InputDriver, _user32
from tyg.ops.killswitch import KillSwitch, KillSwitchTripped

BUDGET_MS = 100  # config/budgets.yaml killswitch_max_latency_ms


def _click_loop(drv, stop_at):
    try:
        while True:
            drv.click(10, 10, hold_ms=0)
            time.sleep(0.005)
    except KillSwitchTripped:
        stop_at.append(time.perf_counter())


def test_trip_stops_running_input_loop_within_budget():
    ks = KillSwitch(enable_hotkey=False, enable_corner=False)
    drv = InputDriver(FakeWindow(), ks, dry_run=True)
    stopped = []
    t = threading.Thread(target=_click_loop, args=(drv, stopped))
    t.start()
    time.sleep(0.1)
    ks.trip("test")
    t.join(1)
    latency_ms = (stopped[0] - ks.tripped_at) * 1000
    assert latency_ms < BUDGET_MS, latency_ms


def test_corner_trips_within_budget():
    pos = [(500, 500)]
    ks = KillSwitch(enable_hotkey=False, enable_corner=True, cursor_fn=lambda: pos[0]).start()
    try:
        time.sleep(0.05)
        assert not ks.tripped
        t0 = time.perf_counter()
        pos[0] = (0, 1)
        assert ks.wait(1.0)
        assert (ks.tripped_at - t0) * 1000 < BUDGET_MS
        assert ks.reason == "corner"
    finally:
        ks.stop()


def test_trip_is_sticky():
    ks = KillSwitch(enable_hotkey=False, enable_corner=False)
    ks.trip("a")
    ks.trip("b")
    assert ks.reason == "a"
    with pytest.raises(KillSwitchTripped):
        ks.check()


@pytest.mark.live
def test_real_hotkey_ctrl_alt_f12_trips_within_budget():
    """Injects a real Ctrl+Alt+F12 keystroke (system-wide) and measures detection latency."""
    ks = KillSwitch(enable_hotkey=True, enable_corner=False, accept_injected=True).start()
    try:
        keys = [0x11, 0x12, 0x7B]  # ctrl, alt, f12
        def kev(vk, up):
            return InputDriver._key(vk, up)
        t0 = time.perf_counter()
        down = (INPUT * 3)(*[kev(k, False) for k in keys])
        _user32.SendInput(3, down, ctypes.sizeof(INPUT))
        try:
            tripped = ks.wait(1.0)
        finally:
            up = (INPUT * 3)(*[kev(k, True) for k in reversed(keys)])
            _user32.SendInput(3, up, ctypes.sizeof(INPUT))
        assert tripped, "hotkey not detected"
        assert ks.reason == "hotkey"
        assert (ks.tripped_at - t0) * 1000 < BUDGET_MS
    finally:
        ks.stop()
