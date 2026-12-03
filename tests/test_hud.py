"""HUD reader: a synthetic negative always runs; the PBS check runs only where the local frames/library exist."""

from pathlib import Path

import numpy as np
import pytest
from tyg.perception.glyphs import GlyphLibrary
from tyg.perception.hud import HudReader

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "assets" / "glyphs" / "hud.npz"


def test_frame_without_hud_is_not_ok():
    reader = HudReader(GlyphLibrary())
    for frame in (np.zeros((1080, 1920, 3), np.uint8), np.full((1080, 1920, 3), 255, np.uint8)):
        st = reader.read(frame)
        assert not st.ok
        assert st.cash is None


@pytest.mark.skipif(not LIB.exists(), reason="HUD glyph library not built (python -m eval.pbs.hud --build)")
def test_pbs_hud_cross_validated_exact_match():
    """Cross-validated: >= 95 % exact and NO confident wrong value. A held-out frame whose digit appears in no other
    frame (e.g. the single gold '6' token frame) must be rejected (low confidence), never misread confidently."""
    from tyg.perception.hud import HudReader

    from eval.pbs.hud import learn, load_samples

    samples = load_samples()
    if len(samples) < 20:
        pytest.skip("labeled frames not available locally")
    ok = n = wrong_confident = 0
    for k in range(5):
        lib, _ = learn([s for i, s in enumerate(samples) if i % 5 != k])
        reader = HudReader(lib)
        for _name, img, cash, tokens in samples[k::5]:
            st = reader.read(img)
            n += 1
            ok += st.cash == cash and st.tokens == tokens
            wrong_confident += (st.cash_reading.ok and st.cash != cash) + (st.tokens_reading.ok and st.tokens != tokens)
    assert wrong_confident == 0
    assert ok / n >= 0.95, f"{ok}/{n}"
