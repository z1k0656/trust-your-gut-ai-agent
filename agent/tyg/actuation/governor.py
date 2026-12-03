"""Latency governor: human-parity pacing for every action (PLAN.md v4 §6, config/latency_profiles.yaml).

The agent asks the governor before it acts: `react()` after the screen settled, `think(kind)` before a decision is
executed, `pace(kind)` before each click/key. Each call sleeps only for what is still missing (time already spent
perceiving or aiming counts). All waits go through injected clock/sleep functions, so the rules are unit-tested.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
PROFILES = ROOT / "config" / "latency_profiles.yaml"


@dataclass
class Profile:
    reaction_delay_ms: float
    min_think_ms: dict[str, float]
    max_clicks_per_s: float
    max_keys_per_s: float
    hover_dwell_ms: float

    @classmethod
    def load(cls, name: str = "human_parity", path: Path = PROFILES) -> Profile:
        p = yaml.safe_load(path.read_text())[name]
        return cls(float(p["reaction_delay_ms"]), {k: float(v) for k, v in p["min_think_ms"].items()},
                   float(p["max_clicks_per_s"]), float(p["max_keys_per_s"]), float(p["hover_dwell_ms"]))


@dataclass
class Governor:
    profile: Profile
    clock: Callable[[], float] = time.perf_counter
    sleep: Callable[[float], None] = time.sleep
    _settled_at: float | None = None
    _last: dict[str, float] = field(default_factory=dict)
    waited_s: float = 0.0  # total time spent waiting on the governor (reported)

    def _wait_until(self, t: float) -> None:
        dt = t - self.clock()
        if dt > 0:
            self.waited_s += dt
            self.sleep(dt)

    def screen_settled(self) -> None:
        """Mark the moment the relevant screen content became stable (start of the reaction window)."""
        self._settled_at = self.clock()

    def react(self) -> None:
        if self._settled_at is not None:
            self._wait_until(self._settled_at + self.profile.reaction_delay_ms / 1000)

    def think(self, kind: str = "other") -> None:
        ms = self.profile.min_think_ms.get(kind, self.profile.min_think_ms.get("other", 0.0))
        start = self._settled_at if self._settled_at is not None else self.clock()
        self._wait_until(start + (self.profile.reaction_delay_ms + ms) / 1000)

    def pace(self, kind: str) -> None:
        """Rate limit: kind 'click' or 'key'."""
        rate = self.profile.max_clicks_per_s if kind == "click" else self.profile.max_keys_per_s
        last = self._last.get(kind)
        if rate > 0 and last is not None:
            self._wait_until(last + 1.0 / rate)
        self._last[kind] = self.clock()
