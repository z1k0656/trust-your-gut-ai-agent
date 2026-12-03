"""Send confined input to the game window (client-pixel coordinates). Kill switch: Ctrl+Alt+F12 or top-left corner.

usage:
  tyg_input.py click X Y [--right] [--move-ms 150]
  tyg_input.py move X Y [--move-ms 150]
  tyg_input.py key NAME [--hold-ms 40]
  tyg_input.py scroll X Y NOTCHES
  tyg_input.py look DX DY [--move-ms 200]   (first-person: relative camera turn; needs locked cursor)
  tyg_input.py aim X Y [--move-ms 200]    (first-person: turn so screen point X,Y goes under the crosshair)
  tyg_input.py here [--right]               (first-person: click at the crosshair)
  tyg_input.py focus
Add --focus to bring the game to the foreground first. Add --dry-run to validate without sending.
"""

from __future__ import annotations

import argparse
import math
import sys

import _common
from tyg.actuation.sendinput import InputDriver, InputRefused
from tyg.nav.camera import CameraModel
from tyg.ops.killswitch import KillSwitch, KillSwitchTripped

# Measured 2026-11-27 with tyg_calib.py at Mouse Sensitivity 50, 1920x1080, FOV 60: screen px per mouse count.
GAIN_X, GAIN_Y = 0.823, 0.845
CAM = CameraModel(px_per_count_x=GAIN_X, px_per_count_y=GAIN_Y)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["click", "move", "key", "scroll", "look", "aim", "here", "focus"])
    ap.add_argument("args", nargs="*", type=str)
    ap.add_argument("--right", action="store_true")
    ap.add_argument("--move-ms", type=float, default=0.0)
    ap.add_argument("--hold-ms", type=float, default=40.0)
    ap.add_argument("--focus", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--pitch", type=float, default=0.0, help="current camera pitch in degrees (aim only)")
    a = ap.parse_args()

    w = _common.require_window(focus=a.focus or a.cmd == "focus")
    if a.cmd == "focus":
        print(f"foreground={w.is_foreground()}")
        return
    with KillSwitch() as ks:
        drv = InputDriver(w, ks, dry_run=a.dry_run)
        try:
            if a.cmd == "click":
                drv.click(float(a.args[0]), float(a.args[1]), button="right" if a.right else "left", move_ms=a.move_ms)
            elif a.cmd == "move":
                drv.move(float(a.args[0]), float(a.args[1]), duration_ms=a.move_ms)
            elif a.cmd == "key":
                drv.key(a.args[0], hold_ms=a.hold_ms)
            elif a.cmd == "scroll":
                drv.scroll(float(a.args[0]), float(a.args[1]), int(a.args[2]))
            elif a.cmd == "look":
                drv.look(int(a.args[0]), int(a.args[1]), duration_ms=a.move_ms)
            elif a.cmd == "aim":
                dx, dy = CAM.counts_to(float(a.args[0]), float(a.args[1]), math.radians(a.pitch))
                drv.look(dx, dy, duration_ms=a.move_ms)
            elif a.cmd == "here":
                drv.click_here(button="right" if a.right else "left", hold_ms=a.hold_ms)
        except (InputRefused, KillSwitchTripped) as e:
            sys.exit(f"REFUSED: {e}")
    print("ok", drv.log[-1].kind, drv.log[-1].detail)


if __name__ == "__main__":
    main()
