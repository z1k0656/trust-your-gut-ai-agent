"""Shared test doubles."""

from tyg.ops.window import Rect

DEFAULT_RECT = Rect(100, 50, 100 + 1920, 50 + 1080)


class FakeWindow:
    """Stands in for GameWindow: fixed client rect, controllable foreground/alive state."""

    def __init__(self, rect=DEFAULT_RECT, fg=True, alive=True):
        self.rect, self.fg, self.alive = rect, fg, alive

    def exists(self):
        return self.alive

    def is_foreground(self):
        return self.fg

    def client_rect(self):
        return self.rect
