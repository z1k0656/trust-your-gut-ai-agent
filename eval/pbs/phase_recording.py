"""Out-of-sample check of the phase detector on recordings (frames it was never tuned on).

usage (dev venv): python -m eval.pbs.phase_recording RUN [--per 8] [--seed 0]
  Classifies every frame of data/recordings/RUN, prints the phase distribution, segment count, flicker rate
  (a phase lasting a single frame between two equal phases), latency, and writes one review sheet with --per random
  frames per detected phase: data/phase_sheets/rec_RUN.png. Accuracy = reviewed sample, recorded in STATUS.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from tyg.perception.phase import to_half  # noqa: E402

from eval.pbs.phase import detector  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--per", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    rec = ROOT / "data" / "recordings" / a.run
    det = detector()
    seq, by_phase, ms = [], defaultdict(list), []
    for p in sorted(rec.glob("*.jpg")):
        im = cv2.imread(str(p))
        t0 = time.perf_counter()
        r = det.detect(im)
        ms.append((time.perf_counter() - t0) * 1000)
        seq.append(r.phase.value)
        by_phase[r.phase.value].append((p, r))
    segs = 1 + sum(seq[i] != seq[i - 1] for i in range(1, len(seq)))
    flicker = sum(1 for i in range(1, len(seq) - 1) if seq[i - 1] == seq[i + 1] != seq[i])
    ms.sort()
    print(f"{a.run}: {len(seq)} frames, phases {dict(Counter(seq).most_common())}")
    print(f"  segments {segs}, single-frame flickers {flicker}, detect ms p50 {ms[len(ms) // 2]:.1f} p95 {ms[int(len(ms) * .95)]:.1f}")
    rng = random.Random(a.seed)
    rows = []
    for ph, items in sorted(by_phase.items()):
        pick = rng.sample(items, min(a.per, len(items)))
        tiles = []
        for p, r in pick:
            t = cv2.resize(to_half(cv2.imread(str(p))), (240, 135), interpolation=cv2.INTER_AREA)
            cv2.rectangle(t, (0, 0), (240, 13), (0, 0, 0), -1)
            cv2.putText(t, f"{ph} {r.prompt or ''} {p.stem}", (2, 10), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (0, 255, 255), 1)
            tiles.append(t)
        tiles += [np.zeros_like(tiles[0])] * (a.per - len(tiles))
        rows.append(np.hstack(tiles))
    out = ROOT / "data" / "phase_sheets" / f"rec_{a.run}.png"
    cv2.imwrite(str(out), np.vstack(rows))
    (ROOT / "data" / "phase_sheets" / f"rec_{a.run}.json").write_text(json.dumps(seq))
    print(f"  review sheet -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
