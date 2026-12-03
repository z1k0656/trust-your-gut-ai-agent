"""Phase detector: which stage of the game is on screen (PLAN.md v4 §5.1). Screen only, no OS state.

Classic CV: normalized cross-correlation of small anchor templates (knowledge/anchors.json; art in
assets/anchors/, git-ignored) plus three cheap cues: overall darkness (loading), cinematic letterbox bars, and the
HUD's token box. The first matching rule wins (order matters). Every result carries the best anchor score so the
agent can treat low-confidence frames as UNKNOWN and wait/re-capture.

Works on any frame size: frames are resized to 960x540 first.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

import cv2
import numpy as np

W, H = 960, 540


class Phase(StrEnum):
    LOADING = "loading"
    BOOT_WARNING = "boot_warning"
    MENU = "menu"
    OPTIONS = "options"
    CHAR_SELECT = "char_select"
    OFFER = "offer"
    CONVERT = "convert"
    SHOWDOWN = "showdown"
    PAUSED = "paused"            # in-run pause menu (Esc): RESUME / ... / NEW RUN / END RUN / BACK TO MENU
    RUN_END = "run_end"          # "CUT!" results screen (RESTART / BACK TO MENU), 2026-12-01
    WHEEL = "wheel"
    SETTLEMENT = "settlement"
    DIALOGUE = "dialogue"
    ROOM = "room"
    UNKNOWN = "unknown"


# Prompt word -> phase, and the key the prompt asks for (bottom-right prompts, FACTS V19-V25)
PROMPT_PHASE = {"pass": Phase.WHEEL, "next_bet": Phase.WHEEL, "confirm": Phase.SETTLEMENT,
                "continue": Phase.DIALOGUE, "skip": Phase.DIALOGUE}
SCREEN_RULES = [("warning", Phase.BOOT_WARNING), ("char_select", Phase.CHAR_SELECT), ("options", Phase.OPTIONS),
                ("menu_logo", Phase.MENU), ("offer", Phase.OFFER), ("convert", Phase.CONVERT),
                ("showdown", Phase.SHOWDOWN), ("run_end", Phase.RUN_END), ("run_end_wrap", Phase.RUN_END),
                ("paused", Phase.PAUSED)]  # run_end_wrap: "THAT'S A WRAP!" summary after an Endless death (run41)


def to_half(frame: np.ndarray) -> np.ndarray:
    if frame.shape[1] == W and frame.shape[0] == H:
        return frame
    return cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)


def gray(img: np.ndarray) -> np.ndarray:
    return img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def white(g: np.ndarray) -> np.ndarray:
    return np.where(g > 190, 255, 0).astype(np.uint8)


def letterbox(half: np.ndarray) -> bool:
    """Cinematic bars: top and bottom ~30 px rows almost entirely black (subtitles may sit inside them)."""
    g = gray(half)
    top, bottom = g[2:30], g[512:538]
    return bool((top < 20).mean() > 0.85 and (bottom < 20).mean() > 0.85 and (g[100:440] > 20).mean() > 0.2)


def hud_present(half: np.ndarray) -> bool:
    """The token box (top-right) is a dark box containing yellow pixels."""
    box = half[22:50, 897:947].astype(int)
    dark = (box.max(axis=2) < 70).mean()
    yellow = ((box[..., 2] > 200) & (box[..., 1] > 140) & (box[..., 0] < 100)).sum()
    return bool(dark > 0.45 and yellow >= 8)


@dataclass
class Anchor:
    name: str
    template: np.ndarray  # gray
    search: tuple[int, int, int, int]
    min_score: float
    mask: bool = False  # match white-text masks instead of gray (prompts on varying backgrounds)

    def __post_init__(self) -> None:
        if self.mask:
            self.template = white(self.template)

    def score(self, g: np.ndarray) -> float:
        x0, y0, x1, y1 = self.search
        region = g[max(y0, 0): min(y1, H), max(x0, 0): min(x1, W)]
        if self.mask:
            region = white(region)
        th, tw = self.template.shape
        if region.shape[0] < th or region.shape[1] < tw:
            return 0.0
        if float(region.std()) < 1.0 or float(self.template.std()) < 1.0:  # flat: NCC undefined
            return 0.0
        return float(cv2.matchTemplate(region, self.template, cv2.TM_CCOEFF_NORMED).max())


@dataclass
class PhaseResult:
    phase: Phase
    prompt: str | None = None           # "pass", "confirm", "continue", "skip", "next_bet"
    hud: bool = False
    letterbox: bool = False
    scores: dict[str, float] = field(default_factory=dict)
    reason: str = ""


class PhaseDetector:
    def __init__(self, anchors: list[Anchor]):
        self.anchors = {a.name: a for a in anchors}

    @classmethod
    def from_files(cls, spec_path: Path, art_dir: Path) -> PhaseDetector:
        spec = json.loads(spec_path.read_text())["anchors"]
        anchors = []
        for name, s in spec.items():
            p = art_dir / f"{name}.png"
            if not p.exists():
                continue
            tmpl = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            x0, y0, x1, y1 = s["box"]
            pad = s.get("pad", 12)
            search = tuple(s.get("search", [x0 - pad, y0 - pad, x1 + pad, y1 + pad]))
            anchors.append(Anchor(name, tmpl, search, s["min"], s.get("mask", False)))
        return cls(anchors)

    def detect(self, frame: np.ndarray) -> PhaseResult:
        half = to_half(frame)
        g = gray(half)
        scores = {n: a.score(g) for n, a in self.anchors.items()}
        hit = {n: scores[n] >= a.min_score for n, a in self.anchors.items()}
        res = PhaseResult(Phase.UNKNOWN, hud=hud_present(half), letterbox=letterbox(half), scores=scores)
        prompts = [(scores[f"prompt_{p}"], p) for p in PROMPT_PHASE if hit.get(f"prompt_{p}")]
        res.prompt = max(prompts)[1] if prompts else None
        if float(g.mean()) < 6:
            res.phase, res.reason = Phase.LOADING, "dark frame"
            return res
        for name, phase in SCREEN_RULES:
            if hit.get(name):
                res.phase, res.reason = phase, f"anchor {name} {scores[name]:.2f}"
                return res
        if res.prompt == "confirm":
            res.phase, res.reason = Phase.SETTLEMENT, "prompt confirm"
            return res
        if hit.get("monitor") and not res.letterbox:  # payout animation shows SKIP before CONFIRM
            res.phase, res.reason = Phase.SETTLEMENT, f"monitor {scores['monitor']:.2f}"
            return res
        if res.prompt in ("pass", "next_bet") or hit.get("wheel_display"):
            res.phase, res.reason = Phase.WHEEL, f"prompt {res.prompt}" if res.prompt else "wheel display"
            return res
        if res.prompt:
            res.phase, res.reason = PROMPT_PHASE[res.prompt], f"prompt {res.prompt}"
            return res
        if res.letterbox:
            res.phase, res.reason = Phase.DIALOGUE, "letterbox"
            return res
        if res.hud:
            res.phase, res.reason = Phase.ROOM, "hud"
            return res
        res.reason = "no rule matched"
        return res


class PhaseTracker:
    """Debounce: report a new phase only after it was detected in `confirm` consecutive frames.

    Recording run01e (1,544 frames at 1 FPS) had 6 single-frame flickers, e.g. an UNLOCKED banner covering the
    settlement monitor for one frame. Until a new phase is confirmed, the previous stable phase is kept.
    """

    def __init__(self, confirm: int = 2):
        self.confirm = confirm
        self.stable: Phase = Phase.UNKNOWN
        self._candidate: Phase | None = None
        self._count = 0

    def update(self, phase: Phase) -> Phase:
        if phase == self.stable:
            self._candidate, self._count = None, 0
            return self.stable
        if phase == self._candidate:
            self._count += 1
        else:
            self._candidate, self._count = phase, 1
        if self._count >= self.confirm:
            self.stable, self._candidate, self._count = phase, None, 0
        return self.stable
