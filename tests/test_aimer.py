from dataclasses import dataclass

import numpy as np
from tyg.nav.aimer import Aimer


@dataclass
class T:
    ok: bool
    text: str


class FakeWorld:
    """Tooltip depends on the accumulated look offset; spots are 40 counts wide, 'A' is centred at x=100."""

    def __init__(self, bias: int = 0):
        self.x = self.y = 0
        self.bias = bias  # aiming error in counts
        self.clicks: list[str] = []

    def look(self, dx, dy, duration_ms=0.0):
        self.x += dx
        self.y += dy

    def label(self) -> str:
        x = self.x + self.bias
        return "A" if 80 <= x < 120 else ("B" if 120 <= x < 160 else "-")

    def click_here(self, button="left", hold_ms=40.0):
        self.clicks.append(self.label())


class Reader:
    def __init__(self, world):
        self.w = world

    def read(self, frame):
        return T(True, self.w.label())


def make(bias=0):
    w = FakeWorld(bias)
    a = Aimer(w, lambda: np.zeros((2, 2, 3), np.uint8), Reader(w), sleep=lambda s: None)
    # aim() converts screen points with the camera model; patch it to "counts = u" for a 1-D world
    a.cam = type("C", (), {"counts_to": staticmethod(lambda u, v, p=0.0: (int(u), int(v)))})()
    return w, a


def test_hits_directly_and_clicks_once():
    w, a = make()
    r = a.aim(100, 0, "A", click=True)
    assert r.ok and r.clicked and r.tries == 1
    assert w.clicks == ["A"]


def test_wrong_hover_is_corrected_by_spiral_never_clicks_wrong_spot():
    w, a = make(bias=25)  # predicted point lands on 'B'
    r = a.aim(100, 0, "A", click=True)
    assert r.ok and r.clicked and r.tries > 1
    assert w.clicks == ["A"]
    assert "B" in r.seen


def test_gives_up_without_clicking():
    w, a = make(bias=500)
    r = a.aim(100, 0, "A", click=True)
    assert not r.ok and not r.clicked
    assert w.clicks == []


def test_go_home_returns_to_reference_view():
    w, a = make()
    a.aim(100, 0, "A")
    a.go_home()
    assert (w.x, w.y) == (0, 0)
