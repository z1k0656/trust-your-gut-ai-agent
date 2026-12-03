"""Shared helpers for Claude's dev tools (eyes and hands). Run with the runtime venv."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))

from tyg.ops import netguard
from tyg.ops.window import GameWindow, find_game_window

netguard.install()  # dev tools never need the network either


def require_window(focus: bool = False) -> GameWindow:
    w = find_game_window()
    if w is None:
        sys.exit("ERROR: game window 'Trust Your Gut' not found (is the game running?)")
    if focus and not w.is_foreground():
        if not w.bring_to_foreground():
            sys.exit("ERROR: could not bring the game window to the foreground")
    return w
