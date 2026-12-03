"""Global kill switch: Ctrl+Alt+F12, or slamming the mouse into the top-left corner of the primary monitor.

Once tripped it stays tripped for the life of the process (fail-safe). Every input path calls `check()`
before sending anything.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import threading
import time
from collections.abc import Callable

HOTKEY = "<ctrl>+<alt>+<f12>"
CORNER_PX = 3
POLL_S = 0.02


class KillSwitchTripped(RuntimeError):
    pass


def _cursor_pos() -> tuple[int, int]:
    pt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


class KillSwitch:
    def __init__(
        self,
        enable_hotkey: bool = True,
        enable_corner: bool = True,
        cursor_fn: Callable[[], tuple[int, int]] = _cursor_pos,
        accept_injected: bool = False,
    ) -> None:
        """accept_injected=False: only physical key presses trip the hotkey (production default).
        Tests set it True to exercise the real OS keyboard hook with synthesized keys."""
        self._accept_injected = accept_injected
        self._pressed: set = set()
        self._event = threading.Event()
        self.reason: str | None = None
        self.tripped_at: float | None = None
        self._cursor_fn = cursor_fn
        self._stop = threading.Event()
        self._listener = None
        self._corner_thread: threading.Thread | None = None
        self._enable_hotkey = enable_hotkey
        self._enable_corner = enable_corner

    # lifecycle -------------------------------------------------------------------------------------
    def start(self) -> KillSwitch:
        if self._enable_hotkey:
            from pynput import keyboard

            combo = set(keyboard.HotKey.parse(HOTKEY))

            def on_press(key, injected=False):
                if injected and not self._accept_injected:
                    return
                self._pressed.add(self._listener.canonical(key))
                if combo <= self._pressed:
                    self.trip("hotkey")

            def on_release(key, injected=False):
                self._pressed.discard(self._listener.canonical(key))

            self._listener = keyboard.Listener(on_press=on_press, on_release=on_release)
            self._listener.daemon = True
            self._listener.start()
            self._listener.wait()
        if self._enable_corner:
            self._corner_thread = threading.Thread(target=self._watch_corner, name="killswitch-corner", daemon=True)
            self._corner_thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._listener is not None:
            self._listener.stop()

    def __enter__(self) -> KillSwitch:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    # state -------------------------------------------------------------------------------------------
    def trip(self, reason: str) -> None:
        if not self._event.is_set():
            self.reason = reason
            self.tripped_at = time.perf_counter()
            self._event.set()

    @property
    def tripped(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise KillSwitchTripped(f"kill switch tripped ({self.reason})")

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)

    def _watch_corner(self) -> None:
        while not self._stop.is_set() and not self._event.is_set():
            x, y = self._cursor_fn()
            if 0 <= x <= CORNER_PX and 0 <= y <= CORNER_PX:
                self.trip("corner")
                return
            time.sleep(POLL_S)
