import csv
from pathlib import Path

import numpy as np
import pytest
from tyg.perception.phase import Phase, PhaseDetector, PhaseTracker, hud_present, letterbox

ROOT = Path(__file__).resolve().parents[1]


def room_like() -> np.ndarray:
    f = np.full((540, 960, 3), 70, np.uint8)
    f[22:50, 897:947] = 10                    # dark token box
    f[30:40, 930:940] = (0, 180, 255)         # yellow digits (BGR)
    return f


def test_cheap_cues():
    f = room_like()
    assert hud_present(f) and not letterbox(f)
    lb = f.copy()
    lb[:32] = 0
    lb[508:] = 0
    assert letterbox(lb)


def test_rules_without_anchors():
    det = PhaseDetector([])
    assert det.detect(np.zeros((1080, 1920, 3), np.uint8)).phase == Phase.LOADING
    assert det.detect(room_like()).phase == Phase.ROOM
    assert det.detect(np.full((540, 960, 3), 70, np.uint8)).phase == Phase.UNKNOWN


def test_tracker_ignores_single_frame_flicker():
    t = PhaseTracker(confirm=2)
    seq = [Phase.ROOM, Phase.ROOM, Phase.DIALOGUE, Phase.ROOM, Phase.WHEEL, Phase.WHEEL, Phase.WHEEL]
    out = [t.update(p) for p in seq]
    assert out == [Phase.UNKNOWN, Phase.ROOM, Phase.ROOM, Phase.ROOM, Phase.ROOM, Phase.WHEEL, Phase.WHEEL]


@pytest.mark.skipif(not (ROOT / "assets" / "anchors" / "monitor.png").exists(), reason="anchors not built locally")
def test_phase_labels_regression():
    import cv2

    from eval.pbs.phase import ART, SHOTS, SPEC

    det = PhaseDetector.from_files(SPEC, ART)
    rows = list(csv.DictReader(open(ROOT / "eval" / "pbs" / "phase_labels.csv")))
    ok = n = 0
    for r in rows:
        im = cv2.imread(str(SHOTS / f"{r['frame']}.png"))
        if im is None:
            continue
        n += 1
        ok += det.detect(im).phase.value == r["phase"]
    if n < 100:
        pytest.skip("frames not available locally")
    assert ok / n >= 0.99, f"{ok}/{n}"
