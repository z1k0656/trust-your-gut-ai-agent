import math

import pytest
from tyg.nav.camera import CameraModel

CAM = CameraModel()


def test_centre_needs_no_turn():
    assert CAM.counts_to(960, 540) == (0, 0)
    assert CAM.counts_to(960, 540, pitch_rad=-0.6) == (0, 0)


def test_small_offsets_match_measured_linear_gain():
    dx, dy = CAM.counts_to(960 + 41.2, 540 + 42.3)  # calib: 50 counts -> 41.2 px (x), 42.3 px (y)
    assert abs(dx - 50) <= 1 and abs(dy - 50) <= 1


def test_large_offsets_turn_less_than_linear():
    dx_lin = (1700 - 960) / CAM.px_per_count_x
    dx, _ = CAM.counts_to(1700, 540)
    assert dx < dx_lin * 0.95  # linear model over-turns (observed in recon)


@pytest.mark.parametrize("pitch", [0.0, -0.5, 0.3])
@pytest.mark.parametrize("u,v", [(960, 540), (100, 900), (1800, 120), (1300, 700)])
def test_project_inverts_turn_to(u, v, pitch):
    d_yaw, d_pitch = CAM.turn_to(u, v, pitch)
    pu, pv = CAM.project(d_yaw, d_pitch, pitch)
    assert math.isclose(pu, u, abs_tol=1e-6) and math.isclose(pv, v, abs_tol=1e-6)
