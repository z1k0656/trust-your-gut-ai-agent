"""Station map: saved camera views relative to the table reference view (PLAN.md v4 §5.2 StationMap).

knowledge/stations.json (positions only, in git):  {name: {"dx": counts, "dy": counts}}  offsets from the table view.
assets/keyframes/<name>.png (game art, git-ignored): the full frame seen at that station, for re-localization.

`goto` turns from the table view by the stored offset, then re-localizes against the station keyframe, so small
drift (turn limits, missed counts) is removed every time a station is visited.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from tyg.nav.camera import CameraModel
from tyg.nav.localizer import DEFAULT_ROI, Shift, correction, measure_consistent

Look = Callable[[int, int], None]
Grab = Callable[[], np.ndarray]


def relocalize(ref: np.ndarray, grab: Grab, look: Look, cam: CameraModel | None = None, rounds: int = 3,
               settle_s: float = 0.4, sleep: Callable[[float], None] = time.sleep,
               roi: tuple[int, int, int, int] = DEFAULT_ROI) -> Shift:
    """Turn until the current view matches `ref` (within 1 count). Raises ValueError if the view is not `ref`."""
    def m() -> Shift:
        return measure_consistent(ref, grab, sleep=sleep, roi=roi)

    s = m()
    for _ in range(rounds):
        if not s.ok():
            raise ValueError(f"view does not match the keyframe (response {s.response:.3f})")
        dx, dy = correction(s, cam)
        if abs(dx) + abs(dy) <= 1:
            return s
        look(dx, dy)
        sleep(settle_s)
        s = m()
    return s


@dataclass
class StationMap:
    offsets: dict[str, tuple[int, int]]
    keyframes: dict[str, np.ndarray]
    rois: dict[str, tuple[int, int, int, int]] = field(default_factory=dict)  # fixed-content region per station

    def roi(self, name: str) -> tuple[int, int, int, int]:
        return self.rois.get(name, DEFAULT_ROI)

    @classmethod
    def load(cls, spec: Path, keyframe_dir: Path) -> StationMap:
        raw = json.loads(spec.read_text()) if spec.exists() else {}
        offsets = {k: (int(v["dx"]), int(v["dy"])) for k, v in raw.items() if not k.startswith("_")}
        frames = {}
        for name in [*offsets, "table"]:
            p = keyframe_dir / f"{name}.png" if name != "table" else keyframe_dir / "table_ref.png"
            if p.exists():
                frames[name] = cv2.imread(str(p))
        rois = {k: tuple(v["roi"]) for k, v in raw.items() if not k.startswith("_") and "roi" in v}
        return cls(offsets, frames, rois)

    def save(self, spec: Path) -> None:
        data = {"_doc": "Look-count offsets from the table reference view (assets/keyframes/table_ref.png); "
                        "keyframes per station in assets/keyframes/<name>.png (local)."}
        data.update({k: {"dx": v[0], "dy": v[1], **({"roi": list(self.rois[k])} if k in self.rois else {})}
                     for k, v in sorted(self.offsets.items())})
        spec.write_text(json.dumps(data, indent=1))

    def goto(self, name: str, at: str, grab: Grab, look: Look, cam: CameraModel | None = None,
             sleep: Callable[[float], None] = time.sleep) -> Shift | None:
        """Move from station `at` (current, already localized) to station `name`; re-localize if a keyframe exists."""
        src = (0, 0) if at == "table" else self.offsets[at]
        dst = (0, 0) if name == "table" else self.offsets[name]
        look(dst[0] - src[0], dst[1] - src[1])
        sleep(0.5)
        ref = self.keyframes.get(name)
        return relocalize(ref, grab, look, cam, sleep=sleep, roi=self.roi(name)) if ref is not None else None
