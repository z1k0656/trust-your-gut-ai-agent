import numpy as np
from tyg.nav.camera import CameraModel
from tyg.nav.localizer import correction, measure


def scene(seed=0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 255, (1080 // 8, 1920 // 8), dtype=np.uint8)
    img = np.kron(base, np.ones((8, 8), np.uint8))  # blocky texture, phase-correlation friendly
    return np.dstack([img] * 3)


def test_measures_known_shift_and_corrects():
    ref = scene()
    cur = np.roll(ref, shift=(-30, -9), axis=(0, 1))  # content moved up 30 px, left 9 px
    s = measure(ref, cur)
    assert s.ok()
    assert abs(s.dx_px + 9) < 0.5 and abs(s.dy_px + 30) < 0.5
    dx, dy = correction(s, CameraModel())
    assert abs(dx - (-9 / 0.823)) <= 1 and abs(dy - (-30 / 0.845)) <= 1


def test_unrelated_view_has_low_response():
    s = measure(scene(1), scene(2))
    assert not s.ok()


def test_consistent_low_response_is_accepted_unrelated_is_not():
    from tyg.nav.localizer import measure_consistent

    ref = scene()
    dim = (ref.astype(float) * 0.55 + 40).astype(np.uint8)  # lighting change, same view, shifted
    cur = np.roll(dim, shift=(3, -4), axis=(0, 1))
    s = measure_consistent(ref, lambda: cur, sleep=lambda t: None)
    assert s.ok() and abs(s.dx_px + 4) < 1
    frames = iter([scene(k) for k in range(5, 10)])
    assert not measure_consistent(ref, lambda: next(frames), sleep=lambda t: None).ok()


def test_majority_vote_ignores_alternating_second_peak():
    from tyg.nav.localizer import measure_consistent

    ref = scene()
    a = np.roll(ref, shift=(2, 5), axis=(0, 1))
    b = np.roll(ref, shift=(0, 0), axis=(0, 1))
    seq = iter([a, b, a, a, b])
    s = measure_consistent(ref, lambda: next(seq), sleep=lambda t: None)
    assert s.ok() and abs(s.dx_px - 5) < 1 and abs(s.dy_px - 2) < 1


def test_coarse_match_finds_large_shift_and_refuses_unrelated():
    from tyg.nav.localizer import coarse_match

    ref = scene()
    cur = np.roll(ref, shift=(300, -160), axis=(0, 1))  # 300 px down, 160 px left: beyond phase correlation's reach
    s = coarse_match(ref, cur, min_score=0.5)
    assert s is not None and abs(s.dx_px + 160) <= 8 and abs(s.dy_px - 300) <= 8
    assert coarse_match(ref, scene(7)) is None


def test_feature_matcher_identifies_shifted_view_and_rejects_noise():
    from tyg.nav.localizer import FeatureMatcher

    a, b = scene(1), scene(2)
    fm = FeatureMatcher({"a": a, "b": b}, min_inliers=30)
    cur = np.roll(a, shift=(120, -200), axis=(0, 1))
    hit = fm.identify(cur)
    assert hit is not None and hit[0] == "a"
    assert abs(hit[1].dx_px + 200) <= 6 and abs(hit[1].dy_px - 120) <= 6
    noise = np.random.default_rng(9).integers(0, 255, a.shape, dtype=np.uint8)
    assert fm.identify(noise) is None
