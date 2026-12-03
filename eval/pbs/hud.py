"""PBS v0 for the HUD reader (PLAN.md v4 §9.1).

usage (dev venv): python -m eval.pbs.hud [--folds 5] [--build]
  Cross-validated exact-match accuracy of cash/tokens on the labeled frames in eval/pbs/hud_labels.csv
  (frames live in data/shots/, local only). --build then learns the library from ALL labeled frames and saves
  it to assets/glyphs/hud.npz for the runtime agent.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))

import cv2  # noqa: E402
from tyg.perception.glyphs import GlyphLibrary  # noqa: E402
from tyg.perception.hud import HudReader, hud_glyphs  # noqa: E402

LABELS = ROOT / "eval" / "pbs" / "hud_labels.csv"
SHOTS = ROOT / "data" / "shots"
LIBRARY = ROOT / "assets" / "glyphs" / "hud.npz"


def load_samples() -> list[tuple[str, object, int, int]]:
    out = []
    with open(LABELS, newline="") as f:
        for row in csv.DictReader(f):
            img = cv2.imread(str(SHOTS / f"{row['frame']}.png"))
            if img is None or img.shape[:2] != (1080, 1920):
                continue
            out.append((row["frame"], img, int(row["cash"]), int(row["tokens"])))
    return out


def learn(samples) -> tuple[GlyphLibrary, list[str]]:
    lib, problems = GlyphLibrary(max_variants=10), []
    for name, img, cash, tokens in samples:
        cg, tg = hud_glyphs(img)
        if not lib.learn(cg, f"{cash:,}"):
            problems.append(f"{name}: cash has {len(cg)} glyphs, label {cash:,}")
        if not lib.learn(tg, str(tokens)):
            problems.append(f"{name}: tokens has {len(tg)} glyphs, label {tokens}")
    return lib, problems


def evaluate(lib: GlyphLibrary, samples) -> tuple[int, int, list[str]]:
    reader, correct, errors = HudReader(lib), 0, []
    for name, img, cash, tokens in samples:
        st = reader.read(img)
        hit = st.cash == cash and st.tokens == tokens
        correct += hit
        if not hit:
            errors.append(f"{name}: read {st.cash_reading.text!r}/{st.tokens_reading.text!r}, want {cash:,}/{tokens}")
        elif not st.ok:
            errors.append(f"{name}: correct but low confidence ({st.cash_reading.confidence:.2f}, margin {st.cash_reading.margin:.2f})")
    return correct, len(samples), errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--build", action="store_true")
    a = ap.parse_args()
    samples = load_samples()
    if not samples:
        sys.exit("no labeled frames found in data/shots/")
    total_ok = total = 0
    all_errors = []
    for k in range(a.folds):
        test = samples[k::a.folds]
        train = [s for i, s in enumerate(samples) if i % a.folds != k]
        lib, problems = learn(train)
        ok, n, errors = evaluate(lib, test)
        total_ok += ok
        total += n
        all_errors += problems + errors
    print(f"HUD exact match (cross-validated, {a.folds} folds): {total_ok}/{total} = {100 * total_ok / total:.1f}%")
    for e in all_errors:
        print("  -", e)
    if a.build:
        lib, problems = learn(samples)
        lib.save(LIBRARY)
        ok, n, _ = evaluate(lib, samples)
        print(f"built {LIBRARY.relative_to(ROOT)}: {sum(len(v) for v in lib.templates.values())} templates "
              f"for {''.join(sorted(lib.templates))!r}; training-set accuracy {ok}/{n}")


if __name__ == "__main__":
    main()
