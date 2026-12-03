"""Hover-sweep the four Memento cages in the Market view (no clicks, no keys): where does the item panel show, and
what does it read? Used to measure the cage targets in knowledge/station_targets.json (2026-12-02).

usage (runtime venv, game in a run, in the room; agreed bot window only):
  tyg_cages.py [--half 80] [--step 20] [--settle-ms 400] [--write]
  tyg_cages.py --check     (read each cage the way the agent does: LiveWorld.read_item, then exit)

For each "Market Memento i" target, walks a (2*half/step+1)^2 grid around its stored (u, v) at its pitch. Per point
it logs whether an item panel is present (panel_top), the title read (closed name list) and the time. Output in
data/sweeps/cages_<time>/ (index.jsonl, ref.jpg, cage<i>_centre.jpg, cage<i>_hit.jpg). --write stores the centre of
the points that read the cage's item name as the new target (needs >= 3 such points).
"""

from __future__ import annotations

import argparse
import json
import sys
import time

import _common
import cv2
import numpy as np
from tyg.actuation.governor import Governor, Profile
from tyg.actuation.sendinput import InputDriver, InputRefused
from tyg.capture.wgc import FrameStream
from tyg.ops.killswitch import KillSwitch, KillSwitchTripped
from tyg.perception.item_panel import panel_top
from tyg.play.agent import Pause
from tyg.play.live import LiveWorld

ROOT = _common.ROOT
CAGES = ("Market Memento 1", "Market Memento 2", "Market Memento 3", "Market Memento 4")


def half(img: np.ndarray) -> np.ndarray:
    return cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2), interpolation=cv2.INTER_AREA)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--half", type=int, default=80)
    ap.add_argument("--step", type=int, default=20)
    ap.add_argument("--settle-ms", type=float, default=400)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    out = ROOT / "data" / "sweeps" / f"cages_{time.strftime('%Y%m%d_%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    idx = open(out / "index.jsonl", "a", encoding="utf-8")

    def log(e: dict) -> None:
        idx.write(json.dumps(e) + "\n")
        idx.flush()

    offs = list(range(-a.half, a.half + 1, a.step))
    w = _common.require_window(focus=True)
    hits: dict[str, list[tuple[float, float, str]]] = {c: [] for c in CAGES}
    with KillSwitch() as ks, FrameStream(w) as stream:
        drv = InputDriver(w, ks)
        world = LiveWorld(drv, stream, Governor(Profile.load("dev")), out, log)
        try:
            time.sleep(0.5)
            world.goto("market")
            time.sleep(0.4)
            if a.check:
                for cage in CAGES:
                    t0 = time.perf_counter()
                    print(f"{cage}: {world.read_item(cage)} ({time.perf_counter() - t0:.1f} s)", flush=True)
                world.aimer.go_home()
                return 0
            cv2.imwrite(str(out / "ref.jpg"), half(world.grab()), [cv2.IMWRITE_JPEG_QUALITY, 90])
            for ci, cage in enumerate(CAGES, start=1):
                u0, v0, pitch = world._target(cage, "market")
                pts = []
                for j, dv in enumerate(offs):  # serpentine
                    row = offs if j % 2 == 0 else offs[::-1]
                    pts += [(u0 + du, v0 + dv) for du in row]
                saved_hit = False
                for u, v in pts:
                    world.aimer._goto(world.cam.counts_to(u, v, pitch))
                    time.sleep(a.settle_ms / 1000)
                    present, text, frame = False, "", None
                    for _ in range(3):  # the panel grows in; take the first frame with a confident name
                        frame = world.grab()
                        present = present or panel_top(frame) is not None
                        t = world.panel.read(frame)
                        if t.ok and t.text in world.vocab:
                            text = t.text
                            break
                        time.sleep(0.1)
                    log({"cage": ci, "u": u, "v": v, "du": u - u0, "dv": v - v0, "panel": present, "name": text})
                    if text:
                        hits[cage].append((u, v, text))
                        if not saved_hit:
                            cv2.imwrite(str(out / f"cage{ci}_hit.jpg"), half(frame), [cv2.IMWRITE_JPEG_QUALITY, 90])
                            saved_hit = True
                    if u == u0 and v == v0:
                        cv2.imwrite(str(out / f"cage{ci}_centre.jpg"), half(frame), [cv2.IMWRITE_JPEG_QUALITY, 90])
                names = sorted({h[2] for h in hits[cage]})
                print(f"{cage}: {len(hits[cage])}/{len(pts)} points read a name {names}", flush=True)
            world.aimer.go_home()
        except (Pause, KillSwitchTripped, InputRefused) as e:
            print(f"STOPPED: {type(e).__name__}: {e}")
            return 2
        finally:
            idx.close()

    res = {}
    for cage, hs in hits.items():
        if len(hs) < 3:
            continue
        name = max({h[2] for h in hs}, key=lambda n: sum(h[2] == n for h in hs))
        us = [h[0] for h in hs if h[2] == name]
        vs = [h[1] for h in hs if h[2] == name]
        res[cage] = (float(np.median(us)), float(np.median(vs)), len(us), name)
    print(json.dumps(res, indent=1))
    (out / "result.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    if a.write and res:
        p = ROOT / "knowledge" / "station_targets.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        for cage, (u, v, n, name) in res.items():
            t = d[cage]["market"]
            t.update(u=round(u, 1), v=round(v, 1), n=n,
                     note=f"item in hanging cage {cage[-1]} (left to right), Mementos; hover-swept "
                          f"{time.strftime('%Y-%m-%d')}: median of {n} points that read the item name ({name})")
        p.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("targets written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
