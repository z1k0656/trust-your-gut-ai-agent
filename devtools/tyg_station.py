"""Station views (look mode only; never clicks or presses keys).

usage:
  tyg_station.py where                       measure the current view against the table keyframe (and stations)
  tyg_station.py home                        re-localize onto the table view (must be near it)
  tyg_station.py try DX DY --out PNG         from the table view, turn by DX,DY, screenshot, turn back
  tyg_station.py save NAME DX DY             from the table view, turn by DX,DY, save keyframe + offset, turn back
  tyg_station.py goto NAME                   from the table view, go to NAME (re-localized); stays there
  tyg_station.py back NAME                   from station NAME, return to the table view (re-localized)
"""

from __future__ import annotations

import argparse
import sys
import time

import _common
import cv2
from tyg.actuation.sendinput import InputDriver
from tyg.capture.wgc import FrameStream
from tyg.nav.localizer import measure
from tyg.nav.stations import StationMap, relocalize
from tyg.ops.killswitch import KillSwitch
from tyg_input import CAM

SPEC = _common.ROOT / "knowledge" / "stations.json"
KEYS = _common.ROOT / "assets" / "keyframes"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["where", "home", "try", "save", "goto", "back"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    smap = StationMap.load(SPEC, KEYS)
    w = _common.require_window(focus=True)
    with KillSwitch() as ks, FrameStream(w) as stream:
        drv = InputDriver(w, ks)
        time.sleep(0.4)

        def grab():
            return stream.latest().image

        def look(dx, dy):
            drv.look(int(dx), int(dy), duration_ms=250)

        if a.cmd == "where":
            for name, kf in smap.keyframes.items():
                s = measure(kf, grab())
                print(f"{name:10s} response {s.response:.3f} shift ({s.dx_px:.1f}, {s.dy_px:.1f}) px  {'MATCH' if s.ok() else ''}")
            return
        if a.cmd == "home":
            s = relocalize(smap.keyframes["table"], grab, look, CAM)
            print(f"at table: residual ({s.dx_px:.1f}, {s.dy_px:.1f}) px, response {s.response:.3f}")
            return
        if a.cmd in ("try", "save"):
            name = a.args[0] if a.cmd == "save" else None
            dx, dy = (int(v) for v in a.args[-2:])
            relocalize(smap.keyframes["table"], grab, look, CAM)
            look(dx, dy)
            time.sleep(0.9)
            frame = grab()
            if a.cmd == "try":
                cv2.imwrite(a.out or "data/shots/station_try.png", cv2.resize(frame, (960, 540)))
            else:
                cv2.imwrite(str(KEYS / f"{name}.png"), frame)
                smap.offsets[name] = (dx, dy)
                smap.save(SPEC)
            look(-dx, -dy)
            time.sleep(0.6)
            s = relocalize(smap.keyframes["table"], grab, look, CAM)
            print(f"{a.cmd} ({dx},{dy}) done; back at table, residual ({s.dx_px:.1f}, {s.dy_px:.1f}) px")
            return
        if a.cmd == "goto":
            s = smap.goto(a.args[0], "table", grab, look, CAM)
            print(f"at {a.args[0]}: {s}")
            return
        if a.cmd == "back":
            s = smap.goto("table", a.args[0], grab, look, CAM)
            print(f"at table: {s}")
            return
    sys.exit(0)


if __name__ == "__main__":
    main()
