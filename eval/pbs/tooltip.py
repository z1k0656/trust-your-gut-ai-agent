"""PBS for the crosshair tooltip title (PLAN.md v4 §9.1).

usage (dev venv):
  python -m eval.pbs.tooltip sheet SWEEP...   group sweep crops by identical title bitmap; write contact sheets
                                              (data/sweeps/_sheets/) and data/sweeps/_uniques.json for labeling
  python -m eval.pbs.tooltip eval [--build]   cross-validated exact match over the labeled uniques in
                                              eval/pbs/tooltip_labels.csv; --build saves assets/glyphs/tooltip.npz

Sweep crops (devtools/tyg_sweep.py) are pasted back into an empty full frame at their crop offset, so the
reader runs with its real full-frame coordinates.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))
sys.path.insert(0, str(ROOT / "devtools"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from tyg.perception.glyphs import GlyphLibrary, _score  # noqa: E402
from tyg.perception.tooltip import TooltipReader, title_glyphs, title_key, title_settled, tooltip_present  # noqa: E402

SWEEPS = ROOT / "data" / "sweeps"
LABELS = ROOT / "eval" / "pbs" / "tooltip_labels.csv"
LIBRARY = ROOT / "assets" / "glyphs" / "tooltip.npz"
CROP = (560, 820, 990, 1420)  # must match devtools/tyg_sweep.py
CLUSTER_IOU = 0.9


def to_frame(crop: np.ndarray) -> np.ndarray:
    frame = np.zeros((1080, 1920, 3), np.uint8)
    y0, y1, x0, x1 = CROP
    frame[y0:y1, x0:x1] = crop
    return frame


def load_crop(sample: str) -> np.ndarray | None:
    img = cv2.imread(str(SWEEPS / f"{sample}.png"))
    return None if img is None else to_frame(img)


def cmd_sheet(sweeps: list[str]) -> None:
    groups: dict[bytes, list[str]] = {}
    absent = animating = 0
    for sw in sweeps:
        for p in sorted((SWEEPS / sw).glob("*.png")):
            frame = to_frame(cv2.imread(str(p)))
            if not tooltip_present(frame):
                absent += 1
                continue
            if not title_settled(title_glyphs(frame)):
                animating += 1
                continue
            groups.setdefault(title_key(frame), []).append(f"{sw}/{p.stem}")
    # Merge exact groups into clusters of near-identical titles (edge pixels vary with the background behind
    # the slightly translucent box): same glyph count and every glyph IoU >= CLUSTER_IOU with the cluster's rep.
    # 0.7 was too loose (merged '35' into '36'); 0.9 keeps different digits apart.
    clusters: list[tuple[list, list[str]]] = []
    for key, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        if not key:
            continue
        gs = title_glyphs(load_crop(members[0]))
        for rep_gs, mem in clusters:
            if len(rep_gs) == len(gs) and all(_score(a.bitmap, b.bitmap) >= CLUSTER_IOU for a, b in zip(rep_gs, gs, strict=True)):
                mem.extend(members)
                break
        else:
            clusters.append((gs, list(members)))
    clusters.sort(key=lambda c: (c[0][0].x0, sum(g.width for g in c[0])))
    uniques = [{"id": i, "rep": mem[0], "count": len(mem), "members": mem} for i, (_, mem) in enumerate(clusters)]
    (SWEEPS / "_uniques.json").write_text(json.dumps(uniques, indent=1))
    out = SWEEPS / "_sheets"
    out.mkdir(exist_ok=True)
    tiles = []
    reader = TooltipReader.from_file(LIBRARY) if LIBRARY.exists() else None
    for u in uniques:
        f = load_crop(u["rep"])
        guess = reader.read(f).text if reader else ""
        u["guess"] = guess
        tile = f[588:632, 1005:1385].copy()
        tile = cv2.copyMakeBorder(tile, 0, 0, 60, 330, cv2.BORDER_CONSTANT, value=(60, 60, 60))
        cv2.putText(tile, str(u["id"]), (4, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
        cv2.putText(tile, guess, (450, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 255, 255), 2)
        tiles.append(tile)
    (SWEEPS / "_uniques.json").write_text(json.dumps(uniques, indent=1))
    per = 20
    for s in range(0, len(tiles), per):
        cv2.imwrite(str(out / f"sheet_{s // per:02d}.png"), np.vstack(tiles[s: s + per]))
    print(f"{sum(u['count'] for u in uniques)} crops with a tooltip, {absent} without; "
          f"{animating} mid-animation (skipped); {len(uniques)} unique titles -> {out} ({(len(tiles) + per - 1) // per} sheets)")


def load_labeled() -> list[tuple[str, str, list[str]]]:
    uniques = {u["id"]: u for u in json.loads((SWEEPS / "_uniques.json").read_text())}
    out = []
    with open(LABELS, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            u = uniques.get(int(row["id"]))
            if u and u["rep"] == row["rep"]:
                out.append((row["rep"], row["label"], u["members"]))
    return out


def learn(samples) -> tuple[GlyphLibrary, list[str]]:
    lib, problems = GlyphLibrary(max_variants=10), []
    for rep, label, _members in samples:
        gs = title_glyphs(load_crop(rep))
        if not lib.learn(gs, label):
            problems.append(f"{rep}: {len(gs)} glyphs vs label {label!r}")
    # Hard examples: crops of the same title whose pixels differ (scenery behind the translucent edges) and that
    # the library reads correctly but not exactly. Their glyphs become extra variants.
    reader = TooltipReader(lib)
    for _rep, label, members in samples:
        for m in members:
            frame = load_crop(m)
            r = reader.read(frame)
            if r.text == label and r.reading.confidence < 0.999:
                lib.learn(title_glyphs(frame), label)
    return lib, problems


def evaluate(lib: GlyphLibrary, samples, members: bool = True) -> dict:
    """Counts per crop: correct+confident, wrong+confident (the dangerous case), rejected (not confident).
    'known' restricts to titles whose characters all exist in the library (the fair accuracy measure)."""
    reader = TooltipReader(lib)
    c = {"n": 0, "correct": 0, "wrong_confident": 0, "rejected": 0, "known_n": 0, "known_correct": 0, "errors": []}
    for rep, label, mem in samples:
        known = all(ch in lib.templates for ch in label if not ch.isspace())
        for s in (mem if members else [rep]):
            t = reader.read(load_crop(s))
            c["n"] += 1
            c["known_n"] += known
            if t.ok and t.text == label:
                c["correct"] += 1
                c["known_correct"] += known
            elif t.ok:
                c["wrong_confident"] += 1
                c["errors"].append(f"WRONG+CONFIDENT {s}: read {t.text!r}, want {label!r}")
            else:
                c["rejected"] += 1
                if known and len(c["errors"]) < 40:
                    c["errors"].append(f"rejected {s}: read {t.text!r} (conf {t.reading.confidence:.2f}, "
                                       f"margin {t.reading.margin:.2f}), want {label!r}")
    return c


def cmd_eval(build: bool, folds: int = 5) -> None:
    samples = load_labeled()
    tot: dict = {}
    for k in range(folds):
        lib, probs = learn([s for i, s in enumerate(samples) if i % folds != k])
        c = evaluate(lib, samples[k::folds])
        for key, v in c.items():
            tot[key] = tot.get(key, [] if key == "errors" else 0) + v
        tot["errors"] = tot.get("errors", []) + probs
    n, kn = tot["n"], max(tot["known_n"], 1)
    print(f"tooltip titles, cross-validated over {len(samples)} unique titles ({folds} folds), {n} crops:")
    print(f"  correct+confident {tot['correct']} ({100 * tot['correct'] / n:.1f}%), rejected {tot['rejected']}, "
          f"WRONG+CONFIDENT {tot['wrong_confident']} ({100 * tot['wrong_confident'] / n:.2f}%)")
    print(f"  on titles whose characters were all seen in training: {tot['known_correct']}/{tot['known_n']} "
          f"= {100 * tot['known_correct'] / kn:.1f}%")
    for e in tot["errors"][:30]:
        print("  -", e)
    if build:
        lib, probs = learn(samples)
        lib.save(LIBRARY)
        c = evaluate(lib, samples)
        print(f"built {LIBRARY.relative_to(ROOT)}: chars {''.join(sorted(lib.templates))!r}; training-set "
              f"{c['correct']}/{c['n']} correct, {c['wrong_confident']} wrong+confident")
        for p in probs:
            print("  !", p)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # unknown-glyph marker is U+FFFD
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sheet")
    s.add_argument("sweeps", nargs="+")
    e = sub.add_parser("eval")
    e.add_argument("--build", action="store_true")
    a = ap.parse_args()
    if a.cmd == "sheet":
        cmd_sheet(a.sweeps)
    else:
        cmd_eval(a.build)


if __name__ == "__main__":
    main()
