import numpy as np
from tyg.nav.camera import CameraModel
from tyg.nav.stations import StationMap, relocalize


def scene(seed=0):
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 255, (1080 // 8 + 60, 1920 // 8 + 60), dtype=np.uint8)
    return np.dstack([np.kron(base, np.ones((8, 8), np.uint8))] * 3)


class World:
    """A big static texture; the camera 'view' is a window whose offset moves with look counts."""

    def __init__(self, start=(0, 0)):
        self.tex = scene()
        self.cam = CameraModel()
        self.x, self.y = 240 + start[0], 240 + start[1]

    def view(self):
        return self.tex[self.y: self.y + 1080, self.x: self.x + 1920]

    def look(self, dx, dy):
        self.x += round(dx * self.cam.px_per_count_x)
        self.y += round(dy * self.cam.px_per_count_y)


def test_relocalize_converges_to_reference():
    w = World()
    ref = w.view().copy()
    w.look(30, -25)  # drift
    s = relocalize(ref, w.view, w.look, sleep=lambda t: None)
    assert abs(s.dx_px) < 2 and abs(s.dy_px) < 2
    assert (w.x, w.y) in {(240 + a, 240 + b) for a in (-1, 0, 1) for b in (-1, 0, 1)}


def test_goto_uses_offset_then_keyframe():
    w = World()
    table = w.view().copy()
    w.look(100, 50)
    station = w.view().copy()
    w.look(-100, -50)
    smap = StationMap({"st": (100, 50)}, {"table": table, "st": station})
    w.look(4, -3)  # small error before moving
    smap.goto("st", "table", w.view, w.look, sleep=lambda t: None)
    assert abs(w.x - (240 + round(100 * 0.823))) <= 1 and abs(w.y - (240 + round(50 * 0.845))) <= 1
