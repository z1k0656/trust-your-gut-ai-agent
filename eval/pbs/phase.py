"""Phase PBS (PLAN.md v4 §9.1).

usage (dev venv):
  python -m eval.pbs.phase anchors           cut anchor templates from their source frames -> assets/anchors/
  python -m eval.pbs.phase sheet             predict every full-screen shot in data/shots/; write contact sheets
                                             (data/phase_sheets/) for review and data/phase_pred.csv
  python -m eval.pbs.phase eval              accuracy vs eval/pbs/phase_labels.csv (frames that are anchor
                                             sources are excluded from the score)
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from tyg.perception.phase import PhaseDetector, to_half  # noqa: E402

SPEC = ROOT / "knowledge" / "anchors.json"
ART = ROOT / "assets" / "anchors"
SHOTS = ROOT / "data" / "shots"
LABELS = ROOT / "eval" / "pbs" / "phase_labels.csv"
PRED = ROOT / "data" / "phase_pred.csv"
SHEETS = ROOT / "data" / "phase_sheets"


def full_screen_shots() -> list[Path]:
    out = []
    for p in sorted(SHOTS.glob("*.png")):
        im = cv2.imread(str(p))
        if im is not None and im.shape[1] / im.shape[0] > 1.7 and im.shape[1] >= 960:
            out.append(p)
    return out


def detector() -> PhaseDetector:
    return PhaseDetector.from_files(SPEC, ART)


def cmd_anchors() -> None:
    spec = json.loads(SPEC.read_text())["anchors"]
    ART.mkdir(parents=True, exist_ok=True)
    for name, s in spec.items():
        im = cv2.imread(str(SHOTS / f"{s['src']}.png"))
        if im is None:
            print(f"  ! {name}: source {s['src']} missing")
            continue
        g = cv2.cvtColor(to_half(im), cv2.COLOR_BGR2GRAY)
        x0, y0, x1, y1 = s["box"]
        cv2.imwrite(str(ART / f"{name}.png"), g[y0:y1, x0:x1])
    print(f"{len(spec)} anchors -> {ART.relative_to(ROOT)}")


def cmd_sheet() -> None:
    det = detector()
    rows, tiles = [], []
    for p in full_screen_shots():
        r = det.detect(cv2.imread(str(p)))
        rows.append((p.stem, r.phase.value, r.prompt or "", r.reason))
        t = cv2.resize(to_half(cv2.imread(str(p))), (320, 180), interpolation=cv2.INTER_AREA)
        cv2.rectangle(t, (0, 0), (320, 34), (0, 0, 0), -1)
        cv2.putText(t, f"{len(tiles)} {p.stem}"[:38], (3, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
        cv2.putText(t, f"{r.phase.value} {r.prompt or ''}", (3, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
        tiles.append(t)
    with open(PRED, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["frame", "phase", "prompt", "reason"])
        w.writerows(rows)
    SHEETS.mkdir(parents=True, exist_ok=True)
    for old in SHEETS.glob("*.png"):
        old.unlink()
    cols, per = 4, 24
    for s in range(0, len(tiles), per):
        chunk = tiles[s: s + per]
        chunk += [np.zeros_like(tiles[0])] * (-len(chunk) % cols)
        grid = np.vstack([np.hstack(chunk[i: i + cols]) for i in range(0, len(chunk), cols)])
        cv2.imwrite(str(SHEETS / f"sheet_{s // per:02d}.png"), grid)
    print(f"{len(rows)} frames; predicted {dict(Counter(r[1] for r in rows))}; sheets -> {SHEETS.relative_to(ROOT)}")


def cmd_eval() -> None:
    det = detector()
    sources = {s["src"] for s in json.loads(SPEC.read_text())["anchors"].values()}
    ok = n = 0
    confusion: Counter = Counter()
    errors = []
    with open(LABELS, newline="") as f:
        for row in csv.DictReader(f):
            if row["frame"] in sources:
                continue
            im = cv2.imread(str(SHOTS / f"{row['frame']}.png"))
            if im is None:
                continue
            r = det.detect(im)
            n += 1
            hit = r.phase.value == row["phase"] and (not row["prompt"] or r.prompt == row["prompt"])
            ok += hit
            confusion[(row["phase"], r.phase.value)] += 1
            if not hit:
                errors.append(f"{row['frame']}: got {r.phase.value}/{r.prompt} ({r.reason}), want {row['phase']}/{row['prompt']}")
    print(f"phase exact (excl. anchor sources): {ok}/{n} = {100 * ok / max(n, 1):.1f}%")
    for (want, got), c in sorted(confusion.items()):
        if want != got:
            print(f"  confusion {want} -> {got}: {c}")
    for e in errors:
        print("  -", e)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["anchors", "sheet", "eval"])
    a = ap.parse_args()
    {"anchors": cmd_anchors, "sheet": cmd_sheet, "eval": cmd_eval}[a.cmd]()


if __name__ == "__main__":
    main()
