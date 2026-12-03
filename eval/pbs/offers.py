"""Offer icon PBS: learn icon templates from labeled offer screens and evaluate (leave-one-screen-out).

usage (dev venv): python -m eval.pbs.offers [--build]
Screens: data/offers/<run>_<time>.png (saved by the play agent; local only).
Labels: eval/pbs/offer_labels.csv (title per card position; empty = card not landed / not visible).
Base templates: assets/offers/icons_base.npz (run 01 shots, hand-cut). --build writes base + learned to icons.npz.
Gate: no confident wrong read. Templates are kept per card position, because the side cards are slanted.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent"))

from tyg.perception.offers import OfferReader, icon_crop, save_templates, to_half  # noqa: E402

LABELS = ROOT / "eval" / "pbs" / "offer_labels.csv"
SCREENS = ROOT / "data" / "offers"
BASE = ROOT / "assets" / "offers" / "icons_base.npz"
OUT = ROOT / "assets" / "offers" / "icons.npz"
POS = ("left", "middle", "right")


def load_samples() -> list[tuple[str, object, list[str | None]]]:
    out = []
    with open(LABELS) as fh:
        for r in csv.DictReader(fh):
            p = SCREENS / f"{r['screen']}.png"
            if p.exists():
                out.append((r["screen"], to_half(cv2.imread(str(p))), [r[k] or None for k in POS]))
    return out


def base_templates() -> list:
    return list(OfferReader.load(BASE).templates) if BASE.exists() else []


def learn(samples) -> list:
    return [(t, icon_crop(half, pos).copy()) for _, half, titles in samples for pos, t in enumerate(titles) if t]


def evaluate(samples) -> tuple[int, int, int, int]:
    """(right, wrong-and-confident, unknown, cards). Held-out titles never seen elsewhere can only be unknown."""
    base = base_templates()
    right = wrong = unknown = n = 0
    for name, half, titles in samples:
        reader = OfferReader(base + learn([s for s in samples if s[0] != name]))
        for pos, want in enumerate(titles):
            if want is None:
                continue
            n += 1
            got = reader.read_card(half, pos).title
            if got is None:
                unknown += 1
            elif got == want:
                right += 1
            else:
                wrong += 1
                print("  WRONG", name, POS[pos], "read", got, "is", want)
    return right, wrong, unknown, n


def main() -> None:
    samples = load_samples()
    right, wrong, unknown, n = evaluate(samples)
    print(f"offer icons leave-one-screen-out: {right}/{n} right, {unknown} unknown, {wrong} wrong-and-confident")
    if "--build" in sys.argv:
        items = base_templates() + learn(samples)
        save_templates(OUT, items)
        print(f"built {OUT.relative_to(ROOT)} ({len(items)} templates)")


if __name__ == "__main__":
    main()
