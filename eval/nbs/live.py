"""Navigation Benchmark Suite, live part (PLAN.md v4 §9.2). HOVER ONLY: never clicks, never presses keys.

usage (runtime venv, game in a run, camera at the frontal table pose):
  python -m eval.nbs.live [--n 100] [--seed 0]
Re-localizes against assets/keyframes/table_ref.png, then aims at N random spots from knowledge/table_spots.json
with the Aimer (hover-verify) and reports first-try success, tries per spot, time per aim and failures.

Robustness: every aim is appended to eval/reports/nbs_<ts>.jsonl immediately. If the game releases the mouse lock
(a popup, cutscene, focus change), the script waits up to --wait-lock seconds for look mode to return; otherwise it
saves a screenshot, writes the summary of what was done, and exits cleanly. The kill switch stops it the same way.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))
sys.path.insert(0, str(ROOT / "devtools"))

import _common  # noqa: E402
import cv2  # noqa: E402
from tyg.actuation.sendinput import InputDriver, InputRefused  # noqa: E402
from tyg.capture.wgc import FrameStream  # noqa: E402
from tyg.nav.aimer import Aimer  # noqa: E402
from tyg.nav.camera import CameraModel  # noqa: E402
from tyg.nav.localizer import measure  # noqa: E402
from tyg.nav.stations import relocalize as relocalize_view  # noqa: E402
from tyg.ops.killswitch import KillSwitch, KillSwitchTripped  # noqa: E402
from tyg.perception.tooltip import TooltipReader  # noqa: E402

SPOTS = ROOT / "knowledge" / "table_spots.json"
REF = ROOT / "assets" / "keyframes" / "table_ref.png"
LIB = ROOT / "assets" / "glyphs" / "tooltip.npz"
CAM = CameraModel(px_per_count_x=0.823, px_per_count_y=0.845)


class Stop(Exception):
    pass


def summarize(results: list[dict], relocs: int, stopped: str | None) -> dict:
    ok = [r for r in results if r["ok"]]
    ms = sorted(r["ms"] for r in results) or [0]
    return {"n": len(results), "success": len(ok), "first_try": sum(r["tries"] == 1 for r in ok),
            "mean_tries_ok": round(sum(r["tries"] for r in ok) / max(len(ok), 1), 2),
            "ms_p50": ms[len(ms) // 2], "ms_p95": ms[max(int(len(ms) * 0.95) - 1, 0)], "wrong_clicks": 0,
            "relocalizations": relocs, "stopped": stopped}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # unknown-glyph marker is U+FFFD
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--wait-lock", type=float, default=10.0)
    a = ap.parse_args()
    spots = json.loads(SPOTS.read_text())
    ref = cv2.imread(str(REF))
    reader = TooltipReader.from_file(LIB)
    rng = random.Random(a.seed)
    pool = sorted(k for k in spots if k != "Column")  # three columns share one title: not verifiable by name
    labels = [rng.choice(pool) for _ in range(a.n)]
    stamp = time.strftime("%Y%m%d_%H%M%S")
    reports = ROOT / "eval" / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    log_path = reports / f"nbs_{stamp}.jsonl"
    w = _common.require_window(focus=True)
    results: list[dict] = []
    relocs = 0
    stopped: str | None = None
    with KillSwitch() as ks, FrameStream(w) as stream, open(log_path, "a") as log:
        drv = InputDriver(w, ks)
        time.sleep(0.5)

        def wait_for_look_mode() -> None:
            t0 = time.perf_counter()
            while not drv.cursor_locked():
                ks.check()
                if time.perf_counter() - t0 > a.wait_lock:
                    raise Stop("game left look mode (mouse lock released)")
                time.sleep(0.2)

        def relocalize() -> float:
            first = measure(ref, stream.latest().image)
            try:
                relocalize_view(ref, lambda: stream.latest().image,
                                lambda dx, dy: drv.look(dx, dy, duration_ms=120), CAM)
            except ValueError as e:
                raise Stop(f"not at the table reference view: {e}") from e
            return abs(first.dx_px) + abs(first.dy_px)

        aimer = Aimer(drv, lambda: stream.latest().image, reader, CAM)
        try:
            wait_for_look_mode()
            relocalize()
            for lab in labels:
                sp = spots[lab]
                t0 = time.perf_counter()
                wait_for_look_mode()
                try:
                    r = aimer.aim(sp["u"], sp["v"], lab, pitch_rad=math.radians(sp["pitch_deg"]), click=False)
                except InputRefused:
                    wait_for_look_mode()  # lock dropped mid-aim: wait, return home, re-measure, retry once
                    aimer.go_home()
                    relocalize()
                    r = aimer.aim(sp["u"], sp["v"], lab, pitch_rad=math.radians(sp["pitch_deg"]), click=False)
                reloc_px = None
                if r.tries > 1 or not r.ok:  # a miss suggests drift: back to the reference view and re-measure
                    aimer.go_home()
                    time.sleep(0.3)
                    reloc_px = round(relocalize(), 1)
                    relocs += 1
                rec = {"label": lab, "ok": r.ok, "tries": r.tries, "seen": r.seen, "reloc_px": reloc_px,
                       "ms": round((time.perf_counter() - t0) * 1000)}
                results.append(rec)
                log.write(json.dumps(rec) + "\n")
                log.flush()
            aimer.go_home()
        except (Stop, InputRefused, KillSwitchTripped) as e:
            stopped = f"{type(e).__name__}: {e}"
            f = stream.latest()
            if f is not None:
                cv2.imwrite(str(reports / f"nbs_{stamp}_stop.png"), f.image)
    summary = summarize(results, relocs, stopped)
    (reports / f"nbs_{stamp}.json").write_text(json.dumps({"summary": summary, "results": results}, indent=1))
    print(json.dumps(summary))
    for r in results:
        if not r["ok"]:
            print("  FAIL", r["label"], "seen", r["seen"][:4])
    if stopped:
        print(f"STOPPED early: {stopped} (screenshot eval/reports/nbs_{stamp}_stop.png)")


if __name__ == "__main__":
    main()
