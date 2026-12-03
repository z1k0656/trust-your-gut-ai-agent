"""Window-confined mouse/keyboard input through Win32 SendInput (PLAN.md R4, §2.2, §5.4).

Every event passes three checks first: kill switch not tripped, game window still exists and is foreground,
and the target point lies inside the game's client area. Coordinates given to this module are always
*client-relative* pixels of the game window.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from tyg.ops.killswitch import CORNER_PX, KillSwitch
from tyg.ops.window import Rect, ensure_dpi_aware

# The bot must never put the cursor near the kill-switch corner (screen (0,0)), or it would trip itself.
# A fullscreen game's client area starts at (0,0), so this zone overlaps it. With both endpoints outside
# this square, a straight move path cannot pass through the CORNER_PX trip zone either.
CORNER_GUARD_PX = max(16, CORNER_PX * 4)

# --- Win32 structures ------------------------------------------------------------------------------------
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x0001, 0x0002, 0x0008
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


_user32 = ctypes.windll.user32
_user32.SendInput.argtypes = (wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_user32.SendInput.restype = wt.UINT

# Virtual-key codes for names used by dev tools and the planner. Extended keys need KEYEVENTF_EXTENDEDKEY.
VK = {
    "esc": 0x1B, "escape": 0x1B, "enter": 0x0D, "return": 0x0D, "space": 0x20, "tab": 0x09, "backspace": 0x08,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "shift": 0x10, "ctrl": 0x11, "alt": 0x12,
    "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
    **{str(d): 0x30 + d for d in range(10)},
    **{chr(c): ord(chr(c).upper()) for c in range(ord("a"), ord("z") + 1)},
}
EXTENDED = {0x25, 0x26, 0x27, 0x28, 0x2E, 0x24, 0x23, 0x21, 0x22}


def _clip_rect() -> tuple[int, int, int, int] | None:
    r = wt.RECT()
    if not _user32.GetClipCursor(ctypes.byref(r)):
        return None
    return r.left, r.top, r.right, r.bottom


class InputRefused(RuntimeError):
    """Raised when an event would violate confinement or focus rules. Nothing was sent."""


class WindowLike(Protocol):
    def exists(self) -> bool: ...
    def is_foreground(self) -> bool: ...
    def client_rect(self) -> Rect: ...


@dataclass
class SentEvent:
    t: float
    kind: str
    detail: dict


@dataclass
class InputDriver:
    window: WindowLike
    killswitch: KillSwitch
    dry_run: bool = False
    log: list[SentEvent] = field(default_factory=list)
    clip_fn: Callable[[], tuple[int, int, int, int] | None] = field(default_factory=lambda: _clip_rect)

    def __post_init__(self) -> None:
        ensure_dpi_aware()

    # --- preconditions ------------------------------------------------------------------------------------
    def _preflight(self) -> Rect:
        self.killswitch.check()
        if not self.window.exists():
            raise InputRefused("game window no longer exists")
        if not self.window.is_foreground():
            raise InputRefused("game window is not the foreground window (focus guard)")
        return self.window.client_rect()

    def _to_screen(self, rect: Rect, x: float, y: float) -> tuple[int, int]:
        if not rect.contains_client(x, y):
            raise InputRefused(f"point ({x:.0f},{y:.0f}) is outside the game client area {rect.width}x{rect.height}")
        sx, sy = int(rect.left + x), int(rect.top + y)
        if 0 <= sx <= CORNER_GUARD_PX and 0 <= sy <= CORNER_GUARD_PX:
            raise InputRefused(f"point ({x:.0f},{y:.0f}) maps to screen ({sx},{sy}), inside the kill-switch corner guard")
        return sx, sy

    # --- low level ------------------------------------------------------------------------------------------
    def _send(self, *inputs: INPUT) -> None:
        arr = (INPUT * len(inputs))(*inputs)
        sent = _user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
        if sent != len(inputs):
            raise OSError(f"SendInput sent {sent}/{len(inputs)} events (error {ctypes.get_last_error()})")

    @staticmethod
    def _abs_coords(sx: int, sy: int) -> tuple[int, int]:
        vx = _user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = _user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = _user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        vh = _user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        nx = round((sx - vx) * 65535 / max(vw - 1, 1))
        ny = round((sy - vy) * 65535 / max(vh - 1, 1))
        return nx, ny

    def _mouse(self, flags: int, sx: int = 0, sy: int = 0, data: int = 0) -> INPUT:
        nx, ny = self._abs_coords(sx, sy)
        return INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(
            nx, ny, data, flags | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, 0, 0)))

    @staticmethod
    def _key(vk: int, up: bool) -> INPUT:
        scan = _user32.MapVirtualKeyW(vk, 0)  # MAPVK_VK_TO_VSC
        flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0)
        return INPUT(type=INPUT_KEYBOARD, u=_INPUTUNION(ki=KEYBDINPUT(0, scan, flags, 0, 0)))

    def _record(self, kind: str, **detail: object) -> None:
        self.log.append(SentEvent(time.perf_counter(), kind, dict(detail)))

    # --- public API (client coordinates) -----------------------------------------------------------------
    def move(self, x: float, y: float, duration_ms: float = 0.0, steps_per_s: int = 120) -> None:
        rect = self._preflight()
        tx, ty = self._to_screen(rect, x, y)
        if duration_ms > 0 and not self.dry_run:
            pt = wt.POINT()
            _user32.GetCursorPos(ctypes.byref(pt))
            n = max(1, int(duration_ms / 1000 * steps_per_s))
            for i in range(1, n + 1):
                self.killswitch.check()
                ix = pt.x + (tx - pt.x) * i / n
                iy = pt.y + (ty - pt.y) * i / n
                self._send(self._mouse(MOUSEEVENTF_MOVE, int(ix), int(iy)))
                time.sleep(duration_ms / 1000 / n)
        elif not self.dry_run:
            self._send(self._mouse(MOUSEEVENTF_MOVE, tx, ty))
        self._record("move", x=x, y=y, sx=tx, sy=ty, duration_ms=duration_ms)

    def click(self, x: float, y: float, button: str = "left", hold_ms: float = 40.0, move_ms: float = 0.0) -> None:
        down, up = {"left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
                    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP)}[button]
        self.move(x, y, duration_ms=move_ms)
        rect = self._preflight()  # re-check after the move: focus or kill switch may have changed
        sx, sy = self._to_screen(rect, x, y)
        if not self.dry_run:
            self._send(self._mouse(MOUSEEVENTF_MOVE | down, sx, sy))
            time.sleep(hold_ms / 1000)
            self._send(self._mouse(MOUSEEVENTF_MOVE | up, sx, sy))  # always release once pressed
        self._record("click", x=x, y=y, button=button)

    def scroll(self, x: float, y: float, notches: int) -> None:
        self.move(x, y)
        rect = self._preflight()
        sx, sy = self._to_screen(rect, x, y)
        if not self.dry_run:
            self._send(self._mouse(MOUSEEVENTF_WHEEL, sx, sy, data=ctypes.c_uint32(120 * notches).value))
        self._record("scroll", x=x, y=y, notches=notches)

    # --- first-person mode (game locks + hides the cursor; the screen centre is the crosshair) -------------
    def cursor_locked(self) -> bool:
        """True when the OS cursor is clipped to a tiny rectangle inside the game client (mouse-look mode)."""
        clip = self.clip_fn()
        if clip is None:
            return False
        left, top, right, bottom = clip
        rect = self.window.client_rect()
        small = (right - left) <= 4 and (bottom - top) <= 4
        inside = rect.left <= left and right <= rect.right and rect.top <= top and bottom <= rect.bottom
        clear_of_corner = not (left <= CORNER_GUARD_PX and top <= CORNER_GUARD_PX)
        return small and inside and clear_of_corner

    def _require_locked(self) -> None:
        self._preflight()
        if not self.cursor_locked():
            raise InputRefused("relative mouse input needs the game to hold the cursor locked (mouse-look mode)")

    @staticmethod
    def _rel(flags: int, dx: int = 0, dy: int = 0) -> INPUT:
        return INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(dx, dy, 0, flags, 0, 0)))

    def look(self, dx: int, dy: int, duration_ms: float = 0.0, steps_per_s: int = 120) -> None:
        """Turn the camera by a relative mouse delta (raw counts). Refused unless the cursor is locked."""
        self._require_locked()
        n = max(1, int(duration_ms / 1000 * steps_per_s)) if duration_ms > 0 else 1
        sent_x = sent_y = 0
        for i in range(1, n + 1):
            self._require_locked()
            tx, ty = round(dx * i / n), round(dy * i / n)
            if not self.dry_run:
                self._send(self._rel(MOUSEEVENTF_MOVE, tx - sent_x, ty - sent_y))
            sent_x, sent_y = tx, ty
            if n > 1:
                time.sleep(duration_ms / 1000 / n)
        self._record("look", dx=dx, dy=dy, duration_ms=duration_ms)

    def click_here(self, button: str = "left", hold_ms: float = 40.0) -> None:
        """Click at the crosshair without moving (first-person mode)."""
        down, up = {"left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
                    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP)}[button]
        self._require_locked()
        if not self.dry_run:
            self._send(self._rel(down))
            time.sleep(hold_ms / 1000)
            self._send(self._rel(up))
        self._record("click_here", button=button)

    def key(self, name: str, hold_ms: float = 40.0) -> None:
        vk = VK.get(name.lower())
        if vk is None:
            raise ValueError(f"unknown key name {name!r}")
        self._preflight()
        if not self.dry_run:
            self._send(self._key(vk, up=False))
            try:
                time.sleep(hold_ms / 1000)
            finally:
                self._send(self._key(vk, up=True))
        self._record("key", name=name)
