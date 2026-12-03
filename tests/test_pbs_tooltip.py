"""Tooltip PBS regression: runs only where the local sweep crops and labels exist (game art is not in git)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UNIQUES = ROOT / "data" / "sweeps" / "_uniques.json"
LABELS = ROOT / "eval" / "pbs" / "tooltip_labels.csv"


@pytest.mark.skipif(not (UNIQUES.exists() and LABELS.exists()), reason="sweep data not available locally")
def test_tooltip_reader_never_confidently_wrong_and_reads_known_titles():
    from eval.pbs.tooltip import evaluate, learn, load_labeled

    samples = load_labeled()
    if len(samples) < 50:
        pytest.skip("too few labeled titles")
    lib, problems = learn(samples)
    assert problems == []
    c = evaluate(lib, samples)
    assert c["wrong_confident"] == 0
    assert c["correct"] / c["n"] >= 0.99
    # cross-validated: unseen characters must be rejected, never misread with confidence
    wrong = 0
    for k in range(5):
        lib_k, _ = learn([s for i, s in enumerate(samples) if i % 5 != k])
        wrong += evaluate(lib_k, samples[k::5])["wrong_confident"]
    assert wrong == 0
