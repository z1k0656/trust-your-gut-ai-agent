"""Target panel PBS: learn the LCD glyphs from labeled Market-view crops and evaluate (leave-one-run-out).

usage (dev venv): python -m eval.pbs.lcd [--build]
Crops: data/lcd/<run>_<time>.png (frame[150:700, 1300:1800], saved by the play agent; local only).
Labels: eval/pbs/lcd_labels.csv (spins, day, cashback, target "paid/total" as shown). Each crop is pasted into a
blank 1920x1080 frame at its original position, so the reader runs exactly as it does live.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))

from tyg.perception.glyphs import GlyphLibrary  # noqa: E402
from tyg.perception.target_panel import LcdClassifier, TargetPanelReader, field_glyphs, parse_amount, target_glyphs  # noqa: E402

LABELS = ROOT / "eval" / "pbs" / "lcd_labels.csv"
CROPS = ROOT / "data" / "lcd"
REF_SRC = "run06_20261201_144308"
REF_BOX = (90, 390, 50, 370)  # y0, y1, x0, x1 inside the crop
LIB = ROOT / "assets" / "glyphs" / "lcd.npz"
TLIB = ROOT / "assets" / "glyphs" / "lcd_target.npz"
REF = ROOT / "assets" / "lcd" / "panel_ref.png"


def to_frame(crop: np.ndarray) -> np.ndarray:
    f = np.zeros((1080, 1920, 3), np.uint8)
    f[150:700, 1300:1800] = crop
    return f


def load_samples():
    out = []
    with open(LABELS) as fh:
        for r in csv.DictReader(fh):
            p = CROPS / f"{r['crop']}.png"
            if p.exists():
                out.append((r, to_frame(cv2.imread(str(p)))))
    return out


def texts(r: dict) -> dict[str, str]:
    sp = int(r["spins"])
    out = {"spins": f"{sp} {'SPIN' if sp == 1 else 'SPINS'} LEFT", "day": f"DAY {r['day']}", "target": r["target"]}
    if r["cashback"]:  # not labeled for every crop
        out["cashback"] = r["cashback"]
    return out


def ref_image() -> np.ndarray:
    y0, y1, x0, x1 = REF_BOX
    return cv2.imread(str(CROPS / f"{REF_SRC}.png"))[y0:y1, x0:x1]


def _add(lib: GlyphLibrary, clf: LcdClassifier, c: str, bitmap) -> None:
    n = len(lib.templates.get(c, ()))
    lib.add(c, bitmap)
    if len(lib.templates[c]) > n:  # stored (not a duplicate, under the variant cap): keep the classifier in step
        clf.add(c, lib.templates[c][-1])


def _learn_hard(lib: GlyphLibrary, clf: LcdClassifier, gs, text: str) -> bool:
    """Add a glyph as a new variant only if the library does not already read it confidently as its label."""
    chars = [c for c in text if not c.isspace()]
    if len(chars) != len(gs):
        return False
    for g, c in zip(gs, chars, strict=True):
        if c not in lib.templates:
            _add(lib, clf, c, g.bitmap)
            continue
        ch, _, margin = clf.match(g.bitmap)
        if ch != c or margin < 0.35:
            _add(lib, clf, c, g.bitmap)
    return True


def learn(samples, ref, passes: int = 1) -> tuple[GlyphLibrary, GlyphLibrary, list[str]]:
    """Top-display glyphs (spins, day, cashback) and target-box glyphs (separate: other font size), learned as
    hard examples from samples whose segmentation matches the label."""
    lib, tlib, bad = GlyphLibrary(max_variants=300), GlyphLibrary(max_variants=300), []
    clf, tclf = LcdClassifier(lib), LcdClassifier(tlib)
    reader = TargetPanelReader(lib, ref)
    for p in range(passes):
        for r, frame in samples:
            cs = reader.crops(frame)
            if cs is None:
                if p == 0:
                    bad.append(f"{r['crop']}: panel not found")
                continue
            for name, want in texts(r).items():
                gs = target_glyphs(cs[name]) if name == "target" else field_glyphs(cs[name], name)
                tgt = name == "target"
                if not _learn_hard(tlib if tgt else lib, tclf if tgt else clf, gs, want) and p == 0:
                    bad.append(f"{r['crop']}: {name} has {len(gs)} glyphs for {want!r}")
    return lib, tlib, bad


def check(reading, r) -> bool:
    paid, total = (parse_amount(x) for x in r["target"].split("/"))
    return (reading.spins, reading.day, reading.paid, reading.total) == (int(r["spins"]), int(r["day"]), paid, total)


def evaluate(samples, ref) -> tuple[int, int, int, int]:
    runs = sorted({r["crop"].split("_")[0] for r, _ in samples})
    ok = n = wrong_conf = rejected = 0
    fields = {"day": 0, "spins": 0, "target": 0}
    for run in runs:  # leave one run out
        lib, tlib, _ = learn([s for s in samples if not s[0]["crop"].startswith(run)], ref)
        reader = TargetPanelReader(lib, ref, tlib)
        for r, frame in samples:
            if not r["crop"].startswith(run):
                continue
            rd = reader.read(frame)
            n += 1
            paid, total = (parse_amount(x) for x in r["target"].split("/"))
            fields["day"] += rd.day == int(r["day"])
            fields["spins"] += rd.spins == int(r["spins"])
            fields["target"] += (rd.paid, rd.total) == (paid, total)
            for k, got, want in (("day", rd.day, int(r["day"])), ("spins", rd.spins, int(r["spins"])),
                                 ("target", rd.total, total)):
                if got is not None and got != want:
                    print("  WRONG FIELD", r["crop"], k, got, want)
            if rd.ok and check(rd, r):
                ok += 1
            elif rd.ok:
                wrong_conf += 1
                print("  WRONG", r["crop"], rd.spins, rd.day, rd.paid, rd.total,
                      {k: v.text for k, v in rd.readings.items()})
            else:
                rejected += 1
    print("  per field:", {k: f"{v}/{n}" for k, v in fields.items()})
    return ok, n, rejected, wrong_conf


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    samples = load_samples()
    ref = ref_image()
    lib, tlib, bad = learn(samples, ref)
    for b in bad[:6]:
        print("  label/segment mismatch:", b)
    ok, n, rejected, wrong = evaluate(samples, ref)
    print(f"LCD leave-one-run-out: {ok}/{n} exact, {rejected} rejected, {wrong} wrong-and-confident")
    if "--build" in sys.argv:
        lib.save(LIB)
        tlib.save(TLIB)
        REF.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(REF), ref)
        reader = TargetPanelReader(lib, ref, tlib)
        good = sum(check(rd, r) for r, f in samples if (rd := reader.read(f)).ok)
        print(f"built {LIB.relative_to(ROOT)} ({sum(len(v) for v in lib.templates.values())} templates, "
              f"{len(bad)} mismatches); in-sample {good}/{len(samples)}")


if __name__ == "__main__":
    main()
