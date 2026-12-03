"""Aimer: turn to a target, verify the hover tooltip, then (optionally) click (PLAN.md v4 §5.2).

Rule: a look-mode click is only sent when the tooltip read *immediately before* the click names the intended
target. Aiming errors therefore become retries, never wrong bets. Everything the Aimer needs is injected
(driver, frame grabber, tooltip reader, camera model), so it is testable without the game.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from tyg.nav.camera import CameraModel


class LookDriver(Protocol):
    def look(self, dx: int, dy: int, duration_ms: float = 0.0) -> None: ...
    def click_here(self, button: str = "left", hold_ms: float = 40.0) -> None: ...


class TitleReader(Protocol):
    def read(self, frame: np.ndarray): ...  # returns an object with .ok and .text


# Offsets (in counts) tried around the predicted aim when the tooltip doesn't match. Fine steps first: a split
# between two rows is a thin horizontal line that a 14-count step jumps over (NBS 2026-11-30).
SPIRAL = [(0, 0), (0, 7), (0, -7), (9, 0), (-9, 0), (18, 0), (-18, 0), (0, 14), (0, -14),
          (18, 14), (-18, -14), (18, -14), (-18, 14), (36, 0), (-36, 0)]


# Wider search for a second attempt (run10, 2026-12-01: a 55-70 px pose error after a turn put the lever outside
# SPIRAL). Same rule: nothing is clicked unless the tooltip read right before the click matches.
SPIRAL_WIDE = SPIRAL + [(0, -40), (0, 40), (-40, 0), (40, 0), (-60, -60), (60, -60), (-60, 60), (60, 60),
                        (0, -80), (0, 80), (-80, 0), (80, 0), (-80, -80), (80, -80)]


@dataclass
class AimResult:
    ok: bool
    text: str
    tries: int
    clicked: bool = False
    seen: list[str] = field(default_factory=list)


class Aimer:
    def __init__(self, driver: LookDriver, grab: Callable[[], np.ndarray], reader: TitleReader,
                 cam: CameraModel | None = None, settle_s: float = 0.15, sleep: Callable[[float], None] = time.sleep):
        self.drv, self.grab, self.reader = driver, grab, reader
        self.cam = cam or CameraModel()
        self.settle_s, self.sleep = settle_s, sleep
        self.offset = (0, 0)  # counts sent since the reference view (the view the screen points refer to)
        self.last_frame: np.ndarray | None = None

    def _goto(self, target: tuple[int, int]) -> None:
        dx, dy = target[0] - self.offset[0], target[1] - self.offset[1]
        if dx or dy:
            self.drv.look(dx, dy, duration_ms=80)
            self.offset = target
        self.sleep(self.settle_s)

    def _read(self, max_reads: int = 16, gap_s: float = 0.06, reader: TitleReader | None = None) -> tuple[bool, str]:
        """Read until two confident reads >= 2 gaps apart agree (the tooltip grows in for up to ~700 ms).

        An unconfident read (tooltip absent, still animating, or unknown glyphs) is retried until max_reads.
        """
        history: list[str] = []
        last = ""
        for _ in range(max_reads):
            frame = self.grab()
            self.last_frame = frame  # the frame of the confirming read (icon catalogue learns from it)
            t = (reader or self.reader).read(frame)
            last = t.text
            history.append(t.text if t.ok else "")
            if len(history) >= 3 and history[-1] and history[-1] == history[-3]:
                return True, history[-1]
            self.sleep(gap_s)
        return False, last

    def aim(self, u: float, v: float, expect: str | Callable[[str], bool], pitch_rad: float = 0.0,
            click: bool = False, max_tries: int | None = None, act: Callable[[], None] | None = None,
            reader: TitleReader | None = None, spiral: list[tuple[int, int]] | None = None) -> AimResult:
        """Aim at reference-view point (u, v); succeed when the tooltip matches `expect`.

        click=True clicks once the hover is verified; `act` replaces the click with another action on the hovered
        spot (hold a key, long press), under the same rule: it only runs right after a matching re-read.
        """
        if act is not None:
            click = True
        match = (lambda s: s == expect) if isinstance(expect, str) else expect
        base = self.cam.counts_to(u, v, pitch_rad)
        seen: list[str] = []
        pattern = spiral or SPIRAL
        for i, (ox, oy) in enumerate(pattern[: max_tries or len(pattern)], start=1):
            self._goto((base[0] + ox, base[1] + oy))
            ok, text = self._read(reader=reader)
            seen.append(text)
            if ok and match(text):
                if not click:
                    return AimResult(True, text, i, False, seen)
                ok2, text2 = self._read(reader=reader)  # re-check right before the click (camera may have been nudged)
                if ok2 and match(text2):
                    (act or self.drv.click_here)()
                    return AimResult(True, text2, i, True, seen)
        return AimResult(False, seen[-1] if seen else "", len(seen), False, seen)

    def go_home(self) -> None:
        """Return to the reference view."""
        self._goto((0, 0))
