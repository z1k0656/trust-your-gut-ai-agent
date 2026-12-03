"""Walking and vent tools (FACTS V81-V84). Only during an agreed bot window; the character must be in the room.

usage (runtime venv):
  tyg_vent.py measure            table view: position error against the table keyframe
  tyg_vent.py cal                strafe/walk short steps and print how the error changes (gains for nav/walk.py)
  tyg_vent.py home               put the character back on the table spot (LiveWorld.return_to_spot)
  tyg_vent.py record             walk the vent route from the table spot and save the vent keyframe (overwrites)
  tyg_vent.py trip [--use]       walk to the vent, kick it if closed, read the tool, use it with --use, walk back

Writes data/vent/<time>/ (events + frames). Kill switch: Ctrl+Alt+F12 or mouse to the top-left corner.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

import _common
from tyg.actuation.governor import Governor, Profile
from tyg.actuation.sendinput import InputDriver
from tyg.capture.wgc import FrameStream
from tyg.nav.walk import measure
from tyg.ops.killswitch import KillSwitch
from tyg.play.live import LiveWorld

ROOT = _common.ROOT


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["measure", "cal", "home", "record", "trip", "peek", "stay", "back", "look"])
    ap.add_argument("--dx", type=int, default=0)
    ap.add_argument("--dy", type=int, default=0)
    ap.add_argument("--use", action="store_true")
    ap.add_argument("--kick", action="store_true", help="kick the vent if no tool shows (once per run!)")
    ap.add_argument("--step-ms", type=int, default=250)
    a = ap.parse_args()
    out = ROOT / "data" / "vent" / time.strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    events = open(out / "events.jsonl", "a", encoding="utf-8")

    def log(e: dict) -> None:
        events.write(json.dumps(e) + "\n")
        events.flush()
        print(json.dumps(e), flush=True)

    w = _common.require_window(focus=True)
    with KillSwitch() as ks, FrameStream(w) as stream:
        drv = InputDriver(w, ks)
        world = LiveWorld(drv, stream, Governor(Profile.load("human_parity")), out, log)
        time.sleep(0.5)
        ref = world.smap.keyframes["table"]

        def m(tag: str):
            time.sleep(0.5)
            f = world.grab()
            e = measure(ref, f)
            alt = measure(ref, f, near=(900, 250, 1450, 560))  # the machine (Level Up / Bet Limit / chips)
            log({"kind": "measure", "tag": tag, **e.as_dict(), "machine": alt.as_dict()})
            return e

        if a.cmd == "measure":
            world.goto("table")
            m("now")
        elif a.cmd == "cal":
            world.goto("table")
            m("start")
            for key, back in (("d", "a"), ("a", "d"), ("w", "s"), ("s", "w")):
                drv.key(key, hold_ms=a.step_ms)
                m(f"{key}{a.step_ms}")
                drv.key(back, hold_ms=a.step_ms)
                m(f"back_{back}{a.step_ms}")
        elif a.cmd == "home":
            world.return_to_spot()
        elif a.cmd == "record":
            world.record_vent()
        elif a.cmd == "look":  # table pose, then a counted turn; saves the frame (route measuring)
            import cv2

            world.view = None
            world.goto("table")
            world.aimer.go_home()
            drv.look(a.dx, a.dy, duration_ms=300)
            time.sleep(0.6)
            cv2.imwrite(str(out / "look.png"), cv2.resize(world.grab(), (960, 540)))
            log({"kind": "look", "dx": a.dx, "dy": a.dy, "frame": str(out / "look.png")})
        elif a.cmd == "stay":
            v = world._vents()["vent1"]
            world._vent_go(v)
            world._vent_localize()
        elif a.cmd == "back":
            v = world._vents()["vent1"]
            world._vent_localize()
            world._vent_back(v)
        elif a.cmd == "peek":
            import math

            v = world._vents()["vent1"]
            world._vent_go(v)
            try:
                world._vent_localize()
                u, w_ = v["tool_uv"]
                world.aimer._goto(world.cam.counts_to(u, w_, math.radians(v["pitch_deg"])))
                time.sleep(1.0)
                f = world.grab()
                import cv2

                cv2.imwrite(str(out / "peek.png"), f)
                t = world.tooltip.read(f)
                from tyg.perception.tooltip import box_top, tooltip_present

                log({"kind": "peek", "text": t.text, "ok": t.ok, "present": tooltip_present(f), "box_top": box_top(f)})
            finally:
                world._vent_back(v)
        elif a.cmd == "trip":
            tool = world.vent_visit(use=None if not a.use else (lambda t: True), kick=a.kick)
            log({"kind": "trip_done", "tool": tool})
    events.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
