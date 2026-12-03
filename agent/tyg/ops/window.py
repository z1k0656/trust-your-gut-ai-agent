"""Locate the game window and its client area in screen coordinates.

Only public window-manager information is used (title, owning process name, rectangles, foreground state).
The game process is never opened for reading (PLAN.md §1.4): the process *name* comes from psutil, which
queries the OS process list, not the game's memory.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass

import psutil
import win32con
import win32gui
import win32process

GAME_TITLE = "Trust Your Gut"
GAME_EXE = "Trust Your Gut.exe"

_dpi_set = False


def ensure_dpi_aware() -> None:
    """Make this process per-monitor DPI aware so all coordinates are physical pixels."""
    global _dpi_set
    if _dpi_set:
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    _dpi_set = True


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def contains_client(self, x: float, y: float) -> bool:
        """True if client-relative (x, y) lies inside this rect's client area."""
        return 0 <= x < self.width and 0 <= y < self.height


@dataclass(frozen=True)
class GameWindow:
    hwnd: int
    pid: int
    title: str

    def exists(self) -> bool:
        return bool(win32gui.IsWindow(self.hwnd))

    def client_rect(self) -> Rect:
        """Client area in screen coordinates (physical pixels)."""
        ensure_dpi_aware()
        _, _, w, h = win32gui.GetClientRect(self.hwnd)
        left, top = win32gui.ClientToScreen(self.hwnd, (0, 0))
        return Rect(left, top, left + w, top + h)

    def window_rect(self) -> Rect:
        ensure_dpi_aware()
        return Rect(*win32gui.GetWindowRect(self.hwnd))

    def is_foreground(self) -> bool:
        return win32gui.GetForegroundWindow() == self.hwnd

    def is_minimized(self) -> bool:
        return bool(win32gui.IsIconic(self.hwnd))

    def bring_to_foreground(self) -> bool:
        """Best-effort focus of the game window. Returns True if it is foreground afterwards."""
        if self.is_minimized():
            win32gui.ShowWindow(self.hwnd, win32con.SW_RESTORE)
        # Attach to the current foreground thread's input queue so SetForegroundWindow is permitted.
        # No keystrokes are synthesized, so nothing leaks into other applications.
        user32 = ctypes.windll.user32
        fg = user32.GetForegroundWindow()
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        me_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        attached = bool(fg_tid and fg_tid != me_tid and user32.AttachThreadInput(me_tid, fg_tid, True))
        try:
            user32.BringWindowToTop(self.hwnd)
            user32.SetForegroundWindow(self.hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(me_tid, fg_tid, False)
        return self.is_foreground()


def find_game_window(title: str = GAME_TITLE, exe: str = GAME_EXE) -> GameWindow | None:
    """Return the visible top-level window whose title matches and whose process is the game."""
    ensure_dpi_aware()
    found: list[GameWindow] = []

    def _cb(hwnd: int, _: object) -> bool:
        if not win32gui.IsWindowVisible(hwnd):
            return True
        if win32gui.GetWindowText(hwnd) != title:
            return True
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            name = psutil.Process(pid).name()
        except psutil.Error:
            return True
        if name.lower() == exe.lower():
            found.append(GameWindow(hwnd=hwnd, pid=pid, title=title))
        return True

    win32gui.EnumWindows(_cb, None)
    return found[0] if found else None
