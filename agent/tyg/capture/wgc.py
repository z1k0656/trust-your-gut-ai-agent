"""Game-window capture (PLAN.md §5.1): Windows Graphics Capture first, mss screen-grab fallback.

Frames are returned as BGR uint8 arrays covering exactly the game's client area.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading
import time
from dataclasses import dataclass

import numpy as np
from tyg.ops.window import GameWindow, Rect

DWMWA_EXTENDED_FRAME_BOUNDS = 9


def _visual_bounds(hwnd: int) -> Rect:
    r = wt.RECT()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r))
    return Rect(r.left, r.top, r.right, r.bottom)


def _crop_to_client(bgra: np.ndarray, window: GameWindow) -> np.ndarray:
    client = window.client_rect()
    h, w = bgra.shape[:2]
    if (w, h) == (client.width, client.height):
        return bgra[:, :, :3].copy()
    vis = _visual_bounds(window.hwnd)
    ox, oy = client.left - vis.left, client.top - vis.top
    out = bgra[oy:oy + client.height, ox:ox + client.width, :3]
    return out.copy()


@dataclass
class CapturedFrame:
    image: np.ndarray  # BGR, client area
    t: float           # time.perf_counter() at arrival
    index: int
    method: str


class FrameStream:
    """Continuous WGC capture; keeps the latest frame and an arrival counter (FPS proxy for benchmarks)."""

    def __init__(self, window: GameWindow, min_interval_ms: int | None = None) -> None:
        from windows_capture import WindowsCapture

        self.window = window
        self._lock = threading.Lock()
        self._latest: CapturedFrame | None = None
        self._count = 0
        self._new = threading.Condition(self._lock)
        self._closed = False
        cap = WindowsCapture(cursor_capture=False, draw_border=False, window_hwnd=window.hwnd,
                             minimum_update_interval=min_interval_ms)

        @cap.event
        def on_frame_arrived(frame, control):
            img = _crop_to_client(frame.frame_buffer, self.window)
            with self._new:
                self._count += 1
                self._latest = CapturedFrame(img, time.perf_counter(), self._count, "wgc")
                self._new.notify_all()

        @cap.event
        def on_closed():
            with self._new:
                self._closed = True
                self._new.notify_all()

        self._control = cap.start_free_threaded()

    @property
    def frame_count(self) -> int:
        return self._count

    def latest(self) -> CapturedFrame | None:
        with self._lock:
            return self._latest

    def wait_next(self, after_index: int = 0, timeout: float = 2.0) -> CapturedFrame | None:
        deadline = time.perf_counter() + timeout
        with self._new:
            while (self._latest is None or self._latest.index <= after_index) and not self._closed:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    return None
                self._new.wait(remaining)
            return self._latest

    def stop(self) -> None:
        try:
            self._control.stop()
        except Exception:
            pass

    def __enter__(self) -> FrameStream:
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()


def grab_mss(window: GameWindow) -> CapturedFrame:
    import mss

    r = window.client_rect()
    with mss.mss() as sct:
        shot = np.asarray(sct.grab({"left": r.left, "top": r.top, "width": r.width, "height": r.height}))
    return CapturedFrame(shot[:, :, :3].copy(), time.perf_counter(), 1, "mss")


def grab(window: GameWindow, timeout: float = 2.0) -> CapturedFrame:
    """One frame of the client area. WGC (works when occluded); falls back to mss (needs the window visible).

    WGC only delivers a frame when the window content changes or on first attach, so a static screen
    still yields its first frame.
    """
    try:
        stream = FrameStream(window)
        try:
            f = stream.wait_next(0, timeout)
        finally:
            stream.stop()
        if f is not None:
            return f
    except Exception:
        pass
    return grab_mss(window)
