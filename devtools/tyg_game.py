"""Launch the game through Steam, or report the game window's status.

usage: tyg_game.py launch [--wait 90] | status
"""

from __future__ import annotations

import argparse
import os
import time

import _common  # noqa: F401
from tyg.ops.window import find_game_window

APP_ID = 4066520


def status() -> None:
    w = find_game_window()
    if w is None:
        print("game: not running")
        return
    r = w.client_rect()
    print(f"game: running pid={w.pid} client={r.width}x{r.height}@({r.left},{r.top}) "
          f"foreground={w.is_foreground()} minimized={w.is_minimized()}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["launch", "status"])
    ap.add_argument("--wait", type=float, default=90.0)
    a = ap.parse_args()
    if a.cmd == "status":
        status()
        return
    if find_game_window() is None:
        os.startfile(f"steam://rungameid/{APP_ID}")  # Steam's own launch URL; no game files touched
        t0 = time.time()
        while time.time() - t0 < a.wait and find_game_window() is None:
            time.sleep(1.0)
    status()


if __name__ == "__main__":
    main()
