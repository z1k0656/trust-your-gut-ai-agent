"""Run a benchmark scenario and record MEASURED results (PLAN.md §9.4).

usage (runtime venv): python bench/run.py S0|S1|S2|S3 [--seconds 30] [--note TEXT]
  S0  desktop, game not running
  S1  game running (menu/idle), no agent work
  S2  game in a run (room), no agent work
  S3  game running + continuous WGC capture (also reports capture FPS as a game-FPS proxy)
Results: bench/results/<timestamp>_<scenario>.json and a summary row appended to docs/BENCHMARKS.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))
sys.path.insert(0, str(ROOT))

from tyg.ops import netguard
from tyg.ops.window import find_game_window

from bench.sampler import Sampler, summarize

netguard.install()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=["S0", "S1", "S2", "S3"])
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--note", default="")
    a = ap.parse_args()

    w = find_game_window()
    if a.scenario == "S0" and w is not None:
        sys.exit("S0 requires the game to be closed")
    if a.scenario in ("S1", "S2", "S3") and w is None:
        sys.exit(f"{a.scenario} requires the game to be running")

    targets = {"agent": os.getpid()}
    if w is not None:
        targets["game"] = w.pid
    sampler = Sampler(targets)
    stream = None
    fps = None
    try:
        if a.scenario == "S3":
            from tyg.capture.wgc import FrameStream

            stream = FrameStream(w)
            time.sleep(1.0)
            c0, t0 = stream.frame_count, time.perf_counter()
        samples = sampler.run_for(a.seconds)
        if stream is not None:
            fps = (stream.frame_count - c0) / (time.perf_counter() - t0)
    finally:
        if stream is not None:
            stream.stop()
        sampler.close()

    summ = summarize(samples)
    rec = {"scenario": a.scenario, "seconds": a.seconds, "note": a.note, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
           "client": None, "capture_fps": fps, "summary": summ, "samples": samples}
    if w is not None:
        r = w.client_rect()
        rec["client"] = [r.width, r.height]
    out = ROOT / "bench" / "results" / f"{time.strftime('%Y%m%d_%H%M%S')}_{a.scenario}.json"
    out.write_text(json.dumps(rec, indent=1))

    s, p = summ["sys"], summ["proc"]
    g = p.get("game", {})
    ag = p.get("agent", {})
    row = (f"| {rec['time']} | {a.scenario} | {a.note} | {s['gpu_vram_used_mb'].get('mean', '')} / {s['gpu_vram_used_mb'].get('max', '')} "
           f"| {g.get('vram_mb', {}).get('max', '-')} | {s['gpu_util_pct'].get('mean', '')} | {g.get('cpu_pct_of_machine', {}).get('mean', '-')} "
           f"| {g.get('rss_mb', {}).get('max', '-')} | {ag.get('cpu_pct_of_machine', {}).get('mean', '-')} | {ag.get('rss_mb', {}).get('max', '-')} "
           f"| {ag.get('vram_mb', {}).get('max', '-')} | {s['ram_used_mb'].get('mean', '')} | {round(fps, 1) if fps else '-'} |\n")
    bm = ROOT / "docs" / "BENCHMARKS.md"
    if not bm.exists():
        bm.write_text(
            "# Benchmarks (MEASURED)\n\nAll values measured on this PC by `bench/run.py` (250 ms sampling). VRAM in MiB, CPU as % of the whole machine (16 threads).\n\n"
            "| Time | Scenario | Note | GPU VRAM used mean / max | Game VRAM max | GPU util % mean | Game CPU % mean | Game RAM MB max "
            "| Agent CPU % mean | Agent RAM MB max | Agent VRAM max | System RAM used MB mean | Capture FPS |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|\n")
    with open(bm, "a", encoding="utf-8") as f:
        f.write(row)
    print(out)
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
