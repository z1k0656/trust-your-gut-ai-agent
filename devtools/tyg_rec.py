"""Record the game's client area to JPEG frames + index.jsonl (for recon, PBS data, replays).

usage: tyg_rec.py [--fps 5] [--seconds 600] [--quality 90] [--out DIR]
Stops on Ctrl+C, when the duration ends, when the kill switch trips, or when the game window closes.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import _common
import cv2
from tyg.capture.wgc import FrameStream
from tyg.ops.killswitch import KillSwitch


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fps", type=float, default=5.0)
    ap.add_argument("--seconds", type=float, default=600.0)
    ap.add_argument("--quality", type=int, default=90)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    w = _common.require_window()
    out = Path(a.out or _common.ROOT / "data" / "recordings" / time.strftime("%Y%m%d_%H%M%S"))
    out.mkdir(parents=True, exist_ok=True)
    period = 1.0 / a.fps
    n = 0
    t0 = time.perf_counter()
    with KillSwitch(enable_corner=False) as ks, FrameStream(w) as stream, open(out / "index.jsonl", "a") as idx:
        next_t = t0
        try:
            while time.perf_counter() - t0 < a.seconds and not ks.tripped and w.exists():
                f = stream.latest()
                if f is not None:
                    name = f"{n:06d}.jpg"
                    cv2.imwrite(str(out / name), f.image, [cv2.IMWRITE_JPEG_QUALITY, a.quality])
                    r = w.client_rect()
                    idx.write(json.dumps({"i": n, "file": name, "t": round(time.time(), 3),
                                          "src_index": f.index, "fg": w.is_foreground(),
                                          "client": [r.left, r.top, r.width, r.height]}) + "\n")
                    n += 1
                next_t += period
                time.sleep(max(0.0, next_t - time.perf_counter()))
        except KeyboardInterrupt:
            pass
    print(f"{out}  frames={n}  seconds={time.perf_counter() - t0:.1f}")


if __name__ == "__main__":
    main()
