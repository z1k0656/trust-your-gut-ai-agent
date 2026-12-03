"""The body-part confirmation after USE on a consumable (run37 day 3, 2026-12-03): the character holds the tool and
a black box at the bottom centre asks "SACRIFICE A HAND?" with a red count ("1 LEFT") and "[LMB] YES  [RMB] NO".
While it is open nothing else can be hovered. Measured on data/runs/run37/stop_132306.png (1920x1080): box rows
774-1009, white title rows 823-843, red count rows 873-889.
"""

from __future__ import annotations

import numpy as np

BOX = (790, 990, 800, 1120)        # y0, y1, x0, x1 inside the box
TITLE = (815, 852, 790, 1150)      # rows/cols of the white question


def sacrifice_prompt(frame: np.ndarray) -> bool:
    y0, y1, x0, x1 = BOX
    box = frame[y0:y1, x0:x1]
    if (box.max(axis=2) < 40).mean() < 0.7:
        return False
    ty0, ty1, tx0, tx1 = TITLE
    white = frame[ty0:ty1, tx0:tx1].min(axis=2) > 200
    return int(white.sum()) >= 800
