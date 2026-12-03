from pathlib import Path

import cv2
import numpy as np
import pytest
from tyg.nav.camera import CameraModel
from tyg.nav.walk import Gains, SpotError, correction_keys, counts_180, measure

REF = Path(__file__).resolve().parents[1] / "assets" / "keyframes" / "table_ref.png"


@pytest.mark.skipif(not REF.exists(), reason="table keyframe is local (git-ignored)")
def test_a_camera_turn_is_not_a_position_error():
    ref = cv2.imread(str(REF))
    assert measure(ref, ref).close(1, 0.001)
    turned = cv2.warpAffine(ref, np.float32([[1, 0, 40], [0, 1, 12]]), (ref.shape[1], ref.shape[0]))
    e = measure(ref, turned)
    assert abs(e.lateral_px) <= 2 and e.scale == 1.0 and e.found


@pytest.mark.skipif(not REF.exists(), reason="table keyframe is local (git-ignored)")
def test_a_closer_view_reads_as_a_larger_scale():
    ref = cv2.imread(str(REF))
    h, w = ref.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), 0, 1.1)
    assert measure(ref, cv2.warpAffine(ref, m, (w, h))).scale > 1.04


def test_corrections_point_the_right_way():
    g = Gains()
    keys = dict(correction_keys(SpotError(40, 1.0, 0.9, 0.9), g, 10, 0.021))
    assert "d" in keys  # D lowers the lateral error (cal 2026-12-03)
    assert dict(correction_keys(SpotError(-40, 1.0, 0.9, 0.9), g, 10, 0.021)).keys() == {"a"}
    assert dict(correction_keys(SpotError(0, 0.9, 0.9, 0.9), g, 10, 0.021)).keys() == {"w"}  # too far
    assert dict(correction_keys(SpotError(0, 1.1, 0.9, 0.9), g, 10, 0.021)).keys() == {"s"}  # too close
    assert correction_keys(SpotError(5, 1.01, 0.9, 0.9), g, 10, 0.021) == []


def test_without_the_far_landmark_only_the_distance_is_corrected():
    keys = correction_keys(SpotError(80, 0.8, 0.7, 0.3), Gains(), 10, 0.021)
    assert [k for k, _ in keys] == ["w"]


def test_half_turn_counts_follow_the_camera_model():
    assert 3550 <= counts_180(CameraModel()) <= 3590
