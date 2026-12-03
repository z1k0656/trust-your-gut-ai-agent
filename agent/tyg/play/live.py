"""LiveWorld: the real game behind the `World` protocol of tyg.play.agent (screen capture + SendInput only).

Navigation: the camera is tracked relative to the current station view (`view`). After the game moves the camera
itself (wheel, settlement, day end), `view` becomes unknown and the next `goto` re-localizes against the table
keyframe (the game returns the camera to the table pose, V34). Station targets live in knowledge/table_spots.json
(table view) and knowledge/station_targets.json (per view).
"""

from __future__ import annotations

import difflib
import json
import math
import time
from pathlib import Path

import cv2

from tyg.actuation.governor import Governor
from tyg.actuation.sendinput import InputDriver
from tyg.capture.wgc import FrameStream
from tyg.nav.aimer import SPIRAL_WIDE, Aimer
from tyg.nav.camera import CameraModel
from tyg.nav.localizer import GRID_PATCHES, TABLE_PATCHES, FeatureMatcher, coarse_match, correction, roi_patches
from tyg.nav.stations import StationMap, relocalize
from tyg.nav.walk import Gains, SpotError, correction_keys, counts_180, measure
from tyg.perception.hud import HudReader
from tyg.perception.item_icons import IconCatalog, crosshair_crop, load_knowledge
from tyg.perception.item_panel import ItemPanelReader, panel_top
from tyg.perception.offers import OfferReader, cards_ready
from tyg.perception.phase import Phase, PhaseDetector, PhaseTracker
from tyg.perception.sacrifice import sacrifice_prompt
from tyg.perception.target_panel import TargetPanelReader
from tyg.perception.tooltip import TooltipReader, small_tooltip_present
from tyg.perception.wheel import relaunch_dome, wheel_result
from tyg.play.agent import Obs, Pause

ROOT = Path(__file__).resolve().parents[3]
CAM = CameraModel(px_per_count_x=0.823, px_per_count_y=0.845)


class LiveWorld:
    def __init__(self, drv: InputDriver, stream: FrameStream, governor: Governor, run_dir: Path,
                 log=lambda e: None, cam: CameraModel = CAM):
        self.drv, self.stream, self.gov, self.cam = drv, stream, governor, cam
        self.run_dir, self.log = run_dir, log
        (run_dir / "frames").mkdir(parents=True, exist_ok=True)
        self.detector = PhaseDetector.from_files(ROOT / "knowledge" / "anchors.json", ROOT / "assets" / "anchors")
        self.tracker = PhaseTracker()
        self.hud = HudReader.from_file(ROOT / "assets" / "glyphs" / "hud.npz")
        self.tooltip = TooltipReader.from_file(ROOT / "assets" / "glyphs" / "tooltip.npz")
        # consumables in vents: a ~130 px tooltip box with a smaller title (V83)
        self.vent_tip = TooltipReader.from_file(ROOT / "assets" / "glyphs" / "tooltip.npz", box_width=90,
                                                min_height=15)
        self.knowledge = load_knowledge()  # item name -> effect, rarity (COLLECTION screen, knowledge/items.json)
        vocab = {n: e.get("rarity") for n, e in self.knowledge.items() if e["kind"] in ("memento", "ball")}
        self.panel = ItemPanelReader.from_file(ROOT / "assets" / "glyphs" / "item_panel.npz", suffix="BALL",
                                               vocab=vocab)
        self.vocab = vocab
        g = ROOT / "assets" / "glyphs"
        self.target_panel = TargetPanelReader.from_files(g / "lcd.npz", ROOT / "assets" / "lcd" / "panel_ref.png",
                                                         g / "lcd_target.npz")
        self.smap = StationMap.load(ROOT / "knowledge" / "stations.json", ROOT / "assets" / "keyframes")
        self.spots = json.loads((ROOT / "knowledge" / "table_spots.json").read_text())
        self.targets = json.loads((ROOT / "knowledge" / "station_targets.json").read_text())
        self.aimer = Aimer(drv, self.grab, self.tooltip, cam)
        self.icons = IconCatalog.load()  # item pictures learned from hovers (item_icons.py)
        if self.icons.prune(set(vocab)):  # pictures stored under misread names before the name list existed
            self.icons.save()
        self.features = FeatureMatcher(self.smap.keyframes)
        self.offers = OfferReader.load(ROOT / "assets" / "offers" / "icons.npz")
        self.view: str | None = None
        self._last_index = 0
        self._last_stable: Phase | None = None
        self._snap_n = 0
        self._last_fail_save = 0.0
        self._last_panel_save = 0.0

    # --- eyes ----------------------------------------------------------------------------------------------------
    def grab(self):
        f = self.stream.latest()
        if f is None:
            raise Pause("no frames from the capture stream")
        return f.image

    def observe(self) -> Obs:
        f = self.stream.wait_next(self._last_index, timeout=0.5) or self.stream.latest()
        if f is None:
            raise Pause("no frames from the capture stream")
        self._last_index = f.index
        res = self.detector.detect(f.image)
        stable = self.tracker.update(res.phase)
        if stable != self._last_stable:
            self.gov.screen_settled()
            self._last_stable = stable
        cash = tokens = None
        if res.hud:
            h = self.hud.read(f.image)
            # Each counter on its own: an unseen token digit must not hide a readable cash value.
            cash = h.cash if h.cash is not None and h.cash_reading.ok else None
            tokens = h.tokens if h.tokens is not None and h.tokens_reading.ok else None
            if (cash is None or tokens is None) and time.perf_counter() - self._last_fail_save > 30:
                self._last_fail_save = time.perf_counter()
                d = ROOT / "data" / "perception_failures"
                d.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(d / f"hud_{time.strftime('%Y%m%d_%H%M%S')}.png"), f.image)
        prompt = res.prompt if res.phase == stable else None
        return Obs(stable, prompt, cash, tokens, self.drv.cursor_locked(), f.t)

    def snapshot(self, tag: str) -> None:
        f = self.stream.latest()
        if f is None:
            return
        self._snap_n += 1
        half = cv2.resize(f.image, (f.image.shape[1] // 2, f.image.shape[0] // 2), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(self.run_dir / "frames" / f"{self._snap_n:04d}_{tag}.jpg"), half,
                    [cv2.IMWRITE_JPEG_QUALITY, 85])

    def save_full(self, name: str) -> Path | None:
        f = self.stream.latest()
        if f is None:
            return None
        p = self.run_dir / name
        cv2.imwrite(str(p), f.image)
        return p

    # --- navigation ------------------------------------------------------------------------------------------------
    def _look(self, dx: int, dy: int) -> None:
        self.drv.look(int(dx), int(dy), duration_ms=250)

    def game_moved_camera(self) -> None:
        self.view = None

    def goto(self, view: str) -> None:
        if self.view == view:
            self.aimer.go_home()
            return
        try:
            if self.view is None:
                time.sleep(0.4)
                self.view = self._find_pose()
                self.aimer.offset = (0, 0)
            else:
                self.aimer.go_home()
            if view != self.view:
                try:
                    self.smap.goto(view, self.view, self.grab, self._look, self.cam)
                except ValueError as e:
                    # The turn came from a verified view, so the pose is close; the keyframe may just look
                    # different (Market stock changes every day and every run). Patch-match if possible,
                    # otherwise trust the counted turn: hover-verify still guards every click.
                    ref = self.smap.keyframes[view]
                    c = coarse_match(ref, self.grab(), patches=self._patches(view), min_score=0.5)
                    if c is not None and abs(c.dx_px) + abs(c.dy_px) < 200:
                        dx, dy = correction(c, self.cam)
                        self._look(dx, dy)
                        time.sleep(0.4)
                    self.log({"kind": "station_fallback", "view": view, "why": str(e),
                              "patch": None if c is None else [round(c.dx_px), round(c.dy_px), round(c.response, 2)]})
                self.view = view
        except ValueError as e:
            self.view = None
            raise Pause(f"lost the camera pose going to {view}: {e}") from e
        self.aimer.offset = (0, 0)
        self.log({"kind": "view", "view": view})
        if view == "market":
            self._save_panel_crop()

    TV_BOX = (200, 740, 620, 1280)  # y0, y1, x0, x1: the TV screen in the settlement view (run41 frames)

    def record_tv(self, tag: str) -> None:
        """Full-res crop of the settlement TV ("BET x MULTIPLIER = payout", TOTAL) at the CONFIRM prompt, for the
        TV reader and the payout model (docs/ENDLESS_PLAN.md 4.1). Labelled later, like the panel crops."""
        f = self.stream.latest()
        if f is None:
            return
        y0, y1, x0, x1 = self.TV_BOX
        d = ROOT / "data" / "tv"
        d.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(d / f"{self.run_dir.name}_{tag}_{time.strftime('%H%M%S')}.png"), f.image[y0:y1, x0:x1])

    def _save_panel_crop(self) -> None:
        """Target panel crop (spins left, day, reward, cashback, paid/total) at the Market view, for building the
        panel reader from real values (labels are added later from the image)."""
        if time.perf_counter() - self._last_panel_save < 20:
            return
        self._last_panel_save = time.perf_counter()
        time.sleep(0.3)
        img = self.grab()
        d = ROOT / "data" / "lcd"
        d.mkdir(parents=True, exist_ok=True)
        name = f"{self.run_dir.name}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        cv2.imwrite(str(d / name), img[150:700, 1300:1800])

    # Search positions (counts, absolute from where the search starts) when no saved view is recognisable:
    # level first (the camera may point at the floor or the ceiling), then sweep sideways.
    SEARCH = [(0, 0), (0, -450), (0, 450), (-550, 0), (-1100, 0), (550, 0), (1100, 0), (1650, 0), (-1650, 0),
              (0, -900), (0, 900),
              # looking steeply at the floor (after putting the collar on, run47 Endless day 11): higher and around
              (0, -1350), (-1100, -900), (1100, -900), (-2200, -900), (2200, -900), (3300, -900), (0, -1800)]

    def _identify(self, frame) -> tuple[str, object] | None:
        """Which saved view is this frame near? ORB features + homography (FeatureMatcher): needs >= 60 inliers
        and a clear win over the runner-up. Returns (station name, Shift) or None."""
        hit = self.features.identify(frame)
        if hit is not None:
            return hit
        best = None  # fallback: translation patches (two must agree)
        for name, ref in self.smap.keyframes.items():
            c = coarse_match(ref, frame, patches=self._patches(name), min_score=0.6)
            if c is not None and (best is None or c.response > best[1].response):
                best = (name, c)
        return best

    def _patches(self, name: str) -> dict:
        if name == "table":
            return TABLE_PATCHES
        return roi_patches(self.smap.rois[name]) if name in self.smap.rois else GRID_PATCHES

    def _find_pose(self) -> str:
        """Recognise a saved view (searching if needed), turn onto it, strict-localize; returns the station name."""
        at = (0, 0)
        for target in self.SEARCH:
            if target != at:
                self._look(target[0] - at[0], target[1] - at[1])
                at = target
                time.sleep(0.5)
            for _ in range(4):  # follow the estimate until the strict match accepts
                hit = self._identify(self.grab())
                if hit is None:
                    break
                name, shift = hit
                self.log({"kind": "identify", "view": name, "dx": round(shift.dx_px), "dy": round(shift.dy_px),
                          "r": round(shift.response, 2), "search_at": list(at)})
                if abs(shift.dx_px) + abs(shift.dy_px) <= 12:  # close: strict match decides
                    try:
                        relocalize(self.smap.keyframes[name], self.grab, self._look, self.cam,
                                   roi=self.smap.roi(name))
                    except ValueError:
                        pass  # patch match within 12 px; hover-verify still guards every click
                    return name
                dx, dy = correction(shift, self.cam)
                self._look(dx, dy)
                time.sleep(0.5)
        raise Pause("camera pose lost: no saved view recognised after the search")

    def _target(self, label: str, view: str) -> tuple[float, float, float]:
        if view == "table" and label in self.spots:
            sp = self.spots[label]
        elif label in self.targets and view in self.targets[label]:
            sp = self.targets[label][view]
        else:
            raise Pause(f"no known position for {label!r} in the {view} view")
        return sp["u"], sp["v"], math.radians(sp["pitch_deg"])

    def hover_do(self, label: str, view: str, action: str, hold_ms: float = 40.0,
                 max_tries: int | None = None, expect=None, panel: bool = False, wide: bool = False) -> bool:
        if self.view != view:
            self.goto(view)
        u, v, pitch = self._target(label, view)
        kind = "key" if action.endswith("space") else "click"

        def act() -> None:
            self.gov.pace(kind)
            if action == "click":
                self.drv.click_here()
            elif action == "hold_click":
                self.drv.click_here(hold_ms=hold_ms)
            elif action == "tap_space":
                self.drv.key("space", hold_ms=40)
            elif action == "hold_space":
                self.drv.key("space", hold_ms=hold_ms)
            elif action == "none":
                pass  # hover-verify only (is the PAY button still there?)
            else:
                raise ValueError(action)

        t0 = time.perf_counter()
        kw = {} if max_tries is None else {"max_tries": max_tries}
        if panel:
            kw["reader"] = self.panel
        if wide:
            kw["spiral"] = SPIRAL_WIDE
        r = self.aimer.aim(u, v, expect or label, pitch_rad=pitch, act=act, **kw)
        self.log({"kind": "aim", "label": label, "view": view, "action": action, "ok": r.ok, "tries": r.tries,
                  "seen": r.seen[:4], "ms": round((time.perf_counter() - t0) * 1000)})
        self.last_hover_text = r.text if r.ok else None  # e.g. the ball a Market basket click bought
        if r.ok and panel and self.aimer.last_frame is not None:
            self._learn_icon(r.text, self.aimer.last_frame)
        if r.ok:
            time.sleep(0.35)  # let the game apply the action before the HUD is read
        return r.ok

    def _learn_icon(self, name: str, frame) -> None:
        """First confident read of an item's title: keep its picture, so it is known without hovering next time."""
        crop = crosshair_crop(frame)
        if self.icons.learn(name, crop):
            self.icons.save()
            out = ROOT / "data" / "items"
            out.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(out / f"{name.replace(' ', '_')}_{time.strftime('%Y%m%d_%H%M%S')}.png"), crop)
            self.log({"kind": "icon_learned", "name": name, "variants": len(self.icons.items[name])})

    def wheel_result(self) -> tuple[str | None, bool]:
        f = self.grab()
        result, self._dome = wheel_result(f), relaunch_dome(f)
        self.snapshot("wheel_pass")  # samples to check the bar/dome finder against (the wheel camera moves)
        self.log({"kind": "wheel_check", "result": result, "dome": None if self._dome is None
                  else [round(self._dome[0]), round(self._dome[1])]})
        return result, self._dome is not None

    def relaunch(self) -> None:
        """Click the Relaunch Button's dome where it was found (free cursor in the wheel view, V16/V19)."""
        if getattr(self, "_dome", None) is None:
            return
        self.pointer_click(*self._dome)
        self.log({"kind": "relaunch_click", "at": [round(self._dome[0]), round(self._dome[1])]})

    CAGE_PROBE = [(0, 0), (12, 0), (-12, 0), (0, -25), (0, 25), (25, 0), (-25, 0)]  # screen px around a cage item

    def read_item(self, label: str) -> str | None:
        """Name of the item at a Market spot without clicking: by its picture if seen before (no tooltip wait),
        else by hovering and matching the item panel's title against the known names (then its picture is kept)."""
        if self.view != "market":
            self.goto("market")
        u, v, pitch = self._target(label, "market")
        self.aimer._goto(self.cam.counts_to(u, v, pitch))
        time.sleep(0.25)
        rec = self.recognize_item()
        if rec.name is not None:
            self.log({"kind": "item_seen", "label": label, "name": rec.name, "by": "picture",
                      "score": round(rec.score, 2)})
            return rec.name
        # The cage items are narrow (a fire extinguisher hovers in a ~30 px column, sweep 2026-12-02) and the
        # Market pose is only good to ~15 px, so probe a few nearby points: a single frame tells whether an item
        # panel is up (cheap); only then wait for a stable title.
        t0 = time.perf_counter()
        r, probes = None, 0
        for du, dv in self.CAGE_PROBE:
            probes += 1
            self.aimer._goto(self.cam.counts_to(u + du, v + dv, pitch))
            time.sleep(0.3)
            if panel_top(self.grab()) is None:
                continue
            r = self.aimer.aim(u + du, v + dv, lambda t: t in self.vocab, pitch_rad=pitch, max_tries=1,
                               reader=self.panel)
            if r.ok:
                break
        ok = r is not None and r.ok
        self.log({"kind": "item_seen", "label": label, "name": r.text if ok else None, "by": "panel",
                  "probes": probes, "seen": r.seen[:3] if r else [], "ms": round((time.perf_counter() - t0) * 1000)})
        if ok and self.aimer.last_frame is not None:
            self._learn_icon(r.text, self.aimer.last_frame)
        return r.text if ok else None

    # --- walking: vent trips (FACTS V81-V84) -------------------------------------------------------------------------
    SPOT_LAT_TOL, SPOT_SCALE_TOL = 10.0, 0.021  # one scale step (0.02) ~ 40 ms of walking
    VENT_TOOLS = ("SAW", "SCISSORS", "PLIERS", "PINCERS", "SCALPEL", "SYRINGE")

    def _vents(self) -> dict:
        if not hasattr(self, "_vent_cfg"):
            p = ROOT / "knowledge" / "vents.json"
            self._vent_cfg = json.loads(p.read_text()) if p.exists() else {}
            kf = ROOT / "assets" / "keyframes" / "vent1.png"
            self._vent_fm = FeatureMatcher({"vent1": cv2.imread(str(kf))}, min_inliers=40) if kf.exists() else None
        return self._vent_cfg

    # The table keyframe was recorded (run01) when the character had never walked: it IS the game's spot, the one
    # all station targets were measured from. The position carries over between days and even through RESTART
    # (run40 began at scale 1.12 after run39's last vent trip), so a reading at a run's start is not a reference.
    DEFAULT_SPOT = (0.0, 1.0)

    def ensure_spot(self) -> None:
        """Day-start check: back onto the spot if a walk (this run or an earlier one) left the character off it."""
        self.return_to_spot()

    def return_to_spot(self, max_steps: int = 8, spot_ref: tuple[float, float] | None = None):
        """Back onto the table spot after walking: camera angle from the table keyframe, then the position from
        parallax (tyg.nav.walk), strafing/walking until the reading matches the day-start reading `spot_ref`
        (the user saw the character stand too far from the Market after a trip; cage 4 then never hovered)."""
        ref = self.smap.keyframes["table"]
        ref_lat, ref_scale = spot_ref or self.DEFAULT_SPOT
        gains = Gains()
        for i in range(max_steps):
            self.view = None
            self.goto("table")
            time.sleep(0.3)
            raw = measure(ref, self.grab())
            e = SpotError(raw.lateral_px - ref_lat, raw.scale / ref_scale, raw.near_score, raw.far_score,
                          raw.near_dx, raw.far_dx)
            keys = correction_keys(e, gains, self.SPOT_LAT_TOL, self.SPOT_SCALE_TOL)
            self.log({"kind": "spot", "step": i, **e.as_dict(), "raw_lat": raw.lateral_px, "raw_scale": raw.scale,
                      "keys": keys})
            if not e.found and not e.near_only:
                raise Pause("walking back: the table landmarks were not found")
            if not keys and e.found:
                return e
            for k, ms in keys:
                self.drv.key(k, hold_ms=ms)
                time.sleep(0.15)
        raise Pause(f"walking back: not on the table spot after {max_steps} corrections")

    def _vent_go(self, v: dict) -> None:
        """Table spot -> standing in front of the vent, looking down at it (counted route from vents.json)."""
        self.goto("table")
        self.aimer.go_home()
        self._look(v["yaw"], 0)
        time.sleep(0.2)
        self.drv.key("w", hold_ms=v["walk_ms"])
        time.sleep(0.3)
        self._look(0, v["pitch"])
        time.sleep(0.5)
        self.view = None

    def _vent_back(self, v: dict) -> None:
        """Reverse of _vent_go from the vent keyframe pose, then position correction on the table spot."""
        self.aimer.go_home()
        c180 = counts_180(self.cam)
        self._look(c180, -v["pitch"])
        time.sleep(0.2)
        # the same hold back ended ~0.12 scale behind the spot every time (2026-12-03): a shorter walk back
        self.drv.key("w", hold_ms=v.get("walk_back_ms", v["walk_ms"]))
        time.sleep(0.3)
        self._look(c180 - v["yaw"], 0)
        time.sleep(0.4)
        self.view = None
        self.return_to_spot(spot_ref=getattr(self, "_spot_ref", None))

    def _vent_localize(self) -> bool:
        """Turn onto the vent keyframe (ORB homography, like the station views). True when matched."""
        if self._vent_fm is None:
            return False
        for _ in range(4):
            hit = self._vent_fm.identify(self.grab())
            if hit is None:
                return False
            shift = hit[1]
            self.log({"kind": "vent_identify", "dx": round(shift.dx_px), "dy": round(shift.dy_px),
                      "r": round(shift.response, 2)})
            if abs(shift.dx_px) + abs(shift.dy_px) <= 12:
                break
            self._look(*correction(shift, self.cam))
            time.sleep(0.4)
        self.view, self.aimer.offset = "vent1", (0, 0)
        return True

    # Screen-px offsets around the expected tool point, nearest first. Tools are thin (a hacksaw's blade did not
    # hover with the crosshair on it, 2026-12-03) and the grille moves when bumped, so a dense grid is probed with a
    # one-frame tooltip check per point; the title is read only where a tooltip box appears.
    VENT_PROBE = sorted(((dx, dy) for dx in range(-140, 141, 20) for dy in range(-80, 81, 20)),
                        key=lambda p: abs(p[0]) + 1.5 * abs(p[1]))

    def _vent_hover(self, v: dict, act=None):
        """Hover the tool lying in the vent (any readable tooltip title); `act` runs (click) right after a matching
        re-read, as in the aimer. Returns an AimResult-like object."""
        from tyg.nav.aimer import AimResult

        pitch = math.radians(v["pitch_deg"])
        u, w = v["tool_uv"]
        seen: list[str] = []
        for i, (du, dw) in enumerate(self.VENT_PROBE, start=1):
            self.aimer._goto(self.cam.counts_to(u + du, w + dw, pitch))
            if not small_tooltip_present(self.grab()):
                continue
            text = self._read_tool()
            seen.append(text or "?")
            if text is None:
                self._save_tip("vent_tip")
                continue
            if act is None:
                return AimResult(True, text, i, False, seen)
            if self._read_tool() == text:  # re-check right before the click
                act()
                return AimResult(True, text, i, True, seen)
        return AimResult(False, seen[-1] if seen else "", len(self.VENT_PROBE), False, seen)

    def _read_tool(self, tries: int = 12) -> str | None:
        """Tool name from the narrow item tooltip: the same known name twice in a row (the vocabulary is six names,
        so a confident-enough read that matches one exactly is accepted; "Saw" read at 0.87, 2026-12-03)."""
        last = None
        for _ in range(tries):
            t = self.vent_tip.read(self.grab())
            name = t.text.upper() if t.present and t.reading.confidence >= 0.8 else None
            name = name if name in self.VENT_TOOLS else None
            if name is not None and name == last:
                return name
            last = name
            time.sleep(0.06)
        return None

    def _save_tip(self, tag: str) -> None:
        """Full frame of an unreadable tooltip (to extend the glyph library)."""
        d = ROOT / "data" / "perception_failures"
        d.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(d / f"{tag}_{time.strftime('%Y%m%d_%H%M%S')}.png"), self.grab())

    def vent_visit(self, use=None, kick: bool = False, spot_ref: tuple[float, float] | None = None) -> str | None:
        """Walk to the vent, kick it (only if `kick`: once per run, a second kick swung the grille back over the
        tool), read the tool and, if use(tool) is true, use it (left click = USE, V83). Always walks back to the
        table spot. Returns the tool's name in capitals (+ ":USED" when used), "EMPTY" when no tool shows, or None
        when the vent view was not recognised."""
        v = self._vents().get("vent1")
        if v is None:
            raise Pause("no vent route (knowledge/vents.json)")
        tool, holding, kicked = None, False, False
        self._spot_ref = spot_ref
        try:
            self._vent_go(v)
            if not self._vent_localize():
                self.log({"kind": "vent", "result": "not_recognised"})
                self.snapshot("vent_unknown")
            else:
                r = self._vent_hover(v)
                if not r.ok and kick:
                    self.aimer.go_home()
                    self.drv.key("f", hold_ms=2000)  # charged kick (V82)
                    kicked = True
                    time.sleep(1.5)
                    # The kick pushes the character back and turns the view: run38 day 1 read "EMPTY" with the
                    # Scissors lying ~370 px left of the probe. Walk back, then look on a fresh trip from the spot.
                    self.snapshot("vent_kicked")
                    self.log({"kind": "vent", "result": "kicked"})
                else:
                    self.snapshot("vent")
                    tool = r.text.upper() if r.ok else "EMPTY"
                    if r.ok and use is not None and use(tool):
                        # USE picks the tool up and asks "SACRIFICE A HAND?" (run37 day 3); walking back while
                        # holding it worked, so the answer is given on the table spot.
                        r2 = self._vent_hover(v, act=self.drv.click_here)
                        holding = r2.clicked and self._wait_for(sacrifice_prompt, 3.0)
                        self.snapshot("vent_used")
                    self.log({"kind": "vent", "result": tool, "seen": r.seen[:4], "holding": holding})
        finally:
            self._vent_back(v)
        if kicked:
            return self.vent_visit(use=use, kick=False, spot_ref=spot_ref)
        if holding:
            return f"{tool}:USED" if self._confirm_sacrifice() else tool
        return tool

    def _wait_for(self, test, timeout_s: float) -> bool:
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout_s:
            if test(self.grab()):
                return True
            time.sleep(0.1)
        return False

    def _confirm_sacrifice(self) -> bool:
        """Answer YES (left click) to "SACRIFICE A ...?". The game then cuts to the target panel with CONTINUE
        (Saw: "3 SPINS LEFT", run37 day 3), handled by the agent's phase loop."""
        if not sacrifice_prompt(self.grab()):
            self.log({"kind": "sacrifice", "ok": False, "why": "prompt gone"})
            return False
        self.gov.pace("click")
        self.drv.click_here()
        gone = self._wait_for(lambda f: not sacrifice_prompt(f), 4.0)
        self.view = None  # the game takes the camera
        self.log({"kind": "sacrifice", "ok": gone})
        return gone

    # --- entering Endless (V89, V93) -------------------------------------------------------------------------------
    # From the table pose: the open elevator's door (run47 2026-12-03), a 3 s walk starts the ride (< 4 s).
    ELEVATOR_LOOK = (2035, -450)
    ELEVATOR_WALK_MS = 3000
    # Dark floor: out of the elevator, the collar lies on the floor grate in front of the table, to the left of the
    # way out ("COLLAR / [LMB] Put on", read as "CDLLAR"). Searched by its tooltip.
    COLLAR_SWEEP = [(dx, dy) for dy in (0, 150, 300, -150, 450) for dx in (0, -300, 300, -600, 600, -900, 900)]

    def enter_endless(self) -> bool:
        """After the day-10 win: ride the elevator and put the collar on (the host's "Welcome downstairs" follows,
        handled by the agent's loop). False when the collar was not found (a snapshot is kept)."""
        self.view = None
        self.goto("table")
        self.aimer.go_home()
        self._look(*self.ELEVATOR_LOOK)
        time.sleep(0.5)
        self.drv.key("w", hold_ms=self.ELEVATOR_WALK_MS)
        time.sleep(8.0)  # the ride (< 4 s) and the gate
        self.snapshot("endless_arrival")
        self.drv.key("w", hold_ms=1700)  # out of the elevator, toward the table
        time.sleep(0.4)
        self._look(-1785, 600)  # face along the table front, look down at the floor
        time.sleep(0.4)
        for attempt in range(3):
            if self._find_collar():
                self.gov.pace("click")
                self.drv.click_here()
                ok = self._wait_for(lambda f: self.detector.detect(f).phase != Phase.ROOM, 8.0)
                self.view = None
                self.log({"kind": "collar", "attempt": attempt, "ok": ok})
                return ok
            self.drv.key("w", hold_ms=500)
            time.sleep(0.3)
        self.snapshot("collar_not_found")
        self.log({"kind": "collar", "ok": False})
        return False

    def _find_collar(self) -> bool:
        """Sweep around the current view until the crosshair shows the collar's tooltip (left on it)."""
        self.aimer.offset = (0, 0)
        for dx, dy in self.COLLAR_SWEEP:
            self.aimer._goto((dx, dy))
            f = self.grab()
            if not small_tooltip_present(f):
                continue
            for _ in range(6):
                t = self.vent_tip.read(self.grab()).text.upper()
                if difflib.SequenceMatcher(None, t, "COLLAR").ratio() >= 0.66:
                    self.log({"kind": "collar_seen", "read": t, "at": [dx, dy]})
                    return True
                time.sleep(0.08)
        return False

    def record_vent(self) -> None:
        """Walk the counted route from the table spot and save the vent keyframe (devtools/tyg_vent.py record)."""
        v = self._vents().get("vent1")
        if v is None:
            raise Pause("no vent route (knowledge/vents.json)")
        self._vent_go(v)
        p = ROOT / "assets" / "keyframes" / "vent1.png"
        cv2.imwrite(str(p), self.grab())
        self.log({"kind": "vent_recorded", "path": str(p)})
        self.aimer.offset = (0, 0)
        self._vent_back(v)

    def recognize_item(self):
        """Name of the item under the crosshair from its picture alone (None = unknown: hover it)."""
        return self.icons.recognize(crosshair_crop(self.grab(), (90, 90)))

    def read_panel(self):
        """Target panel at the Market view (call right after goto("market")): best of up to 3 frames."""
        if self.view != "market":
            return None
        best = None
        for _ in range(3):
            pr = self.target_panel.read(self.grab())
            n = sum(v is not None for v in (pr.day, pr.spins, pr.paid, pr.total))
            if best is None or n > best[0]:
                best = (n, pr)
            if n == 4:
                break
            time.sleep(0.1)
        return best[1] if best else None

    END_RUN_XY = (230, 650)  # pause menu "END RUN", then the same spot reads "ARE YOU SURE?" (2026-12-01)

    def end_run(self) -> None:
        """Soft lock (no cash, nothing on the table, spins left): Esc -> PAUSED -> END RUN -> confirm -> CUT!."""
        self.gov.pace("key")
        self.drv.key("escape")
        time.sleep(1.0)
        if self.detector.detect(self.grab()).phase != Phase.PAUSED:
            raise Pause("end run: the pause menu did not open")
        for _ in range(2):  # END RUN, then ARE YOU SURE? at the same place
            self.gov.pace("click")
            self.drv.move(*self.END_RUN_XY, duration_ms=200)
            time.sleep(0.2)
            self.drv.click(*self.END_RUN_XY)
            time.sleep(1.2)
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < 15:
            if self.detector.detect(self.grab()).phase == Phase.RUN_END:
                self.log({"kind": "end_run"})
                return
            time.sleep(0.5)
        raise Pause("end run: no CUT! screen after confirming")

    CHIP_1 = (962.0, 512.0)  # leftmost chip (value 1) in the table view; chips show a yellow ring, no tooltip

    def select_chip_1(self) -> bool:
        """Select the 1-chip: a spot click only adds a chip when one is selected (run 01 notes, V17)."""
        self.goto("table")
        base = self.cam.counts_to(self.CHIP_1[0], self.CHIP_1[1], math.radians(-30.0))
        for ox, oy in ((0, 0), (0, 6), (0, -6), (6, 0), (-6, 0)):
            self.aimer._goto((base[0] + ox, base[1] + oy))
            time.sleep(0.25)
            ring = float(self._yellow(self.grab()[500:580, 920:1000]).mean())
            if ring >= 0.04:
                self.gov.pace("click")
                self.drv.click_here()
                self.log({"kind": "chip_select", "ring": round(ring, 3)})
                time.sleep(0.3)
                return True
        self.log({"kind": "chip_select", "ring": 0.0, "ok": False})
        return False

    # --- run end -> next run ----------------------------------------------------------------------------------------
    RESTART_XY = (200, 975)  # "RESTART" on the CUT! screen (full-res client px), measured 2026-12-01

    def restart(self, timeout_s: float = 30.0) -> None:
        """Click RESTART on the CUT! screen (free cursor) and wait for the new run's room. RESTART starts a new run
        with the same character at once (no character select, 2026-12-01)."""
        frame = self.grab()
        if self.detector.detect(frame).phase != Phase.RUN_END or self.drv.cursor_locked():
            raise Pause("restart requested but the CUT! screen is not showing with a free cursor")
        self.gov.think("other")
        self.drv.move(*self.RESTART_XY, duration_ms=200)
        time.sleep(0.3)
        self.gov.pace("click")
        self.drv.click(*self.RESTART_XY)
        self.log({"kind": "restart_click"})
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout_s:
            time.sleep(0.5)
            o = self.observe()
            if o.phase == Phase.ROOM:
                self.view = None
                return
        raise Pause("clicked RESTART but no room appeared")

    # --- offers: the microphone in the room, the offer screen ---------------------------------------------------------
    MIC_REGION = (0, 300, 1000, 1560)  # y0, y1, x0, x1 in the table view (the Level Up stripes below are yellow too)

    @staticmethod
    def _yellow(img):
        r = img.astype(int)
        b, g, rr = r[..., 0], r[..., 1], r[..., 2]
        return (rr > 190) & (g > 150) & (b < 120) & (rr - b > 110)

    def find_mic(self) -> tuple[float, float] | None:
        """Screen point of the hanging microphone in the table view (largest yellow blob up top), or None."""
        if self.view != "table":
            return None
        self.aimer.go_home()
        time.sleep(0.3)
        y0, y1, x0, x1 = self.MIC_REGION
        m = self._yellow(self.grab()[y0:y1, x0:x1]).astype("uint8")
        n, _, st, cen = cv2.connectedComponentsWithStats(m)
        blobs = [(st[i, 4], cen[i][0] + x0, cen[i][1] + y0) for i in range(1, n) if st[i, 4] >= 350]
        if not blobs:
            return None
        _, u, v = max(blobs)
        return float(u), float(v)

    def click_mic(self, uv: tuple[float, float]) -> bool:
        """Aim at the microphone, check it is under the crosshair (it shows no tooltip), click, expect the offer."""
        sp = self.targets.get("LEVER", {}).get("table", {"pitch_deg": -30.0})
        base = self.cam.counts_to(uv[0], uv[1], math.radians(sp["pitch_deg"]))
        for ox, oy in ((0, 0), (0, 12), (0, -12), (10, 0), (-10, 0)):
            self.aimer._goto((base[0] + ox, base[1] + oy))
            time.sleep(0.25)
            centre = self.grab()[520:560, 940:980]
            frac = float(self._yellow(centre).mean())
            if frac >= 0.15:
                self.gov.pace("click")
                self.drv.click_here()
                self.log({"kind": "mic_click", "yellow": round(frac, 2)})
                t0 = time.perf_counter()
                while time.perf_counter() - t0 < 6.0:
                    time.sleep(0.3)
                    if self.observe().phase == Phase.OFFER:
                        self.view = None
                        return True
                return False
        self.log({"kind": "mic_click", "yellow": 0.0, "ok": False})
        return False

    def read_offers(self):
        """Read the cards once they have all landed and two reads 0.8 s apart agree (up to ~10 s)."""
        prev = None
        cards = None
        for _ in range(12):
            frame = self.grab()
            if cards_ready(frame):
                cards = self.offers.read(frame)
                key = [c.title for c in cards]
                if prev is not None and key == prev:
                    break
                prev = key
            time.sleep(0.8)
        d = ROOT / "data" / "offers"
        d.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(d / f"{self.run_dir.name}_{time.strftime('%Y%m%d_%H%M%S')}.png"), self.grab())
        if cards is None:
            raise Pause("offer cards never finished landing")
        return cards

    # --- CONVERT screens (free cursor, click pockets on the wheel) ---------------------------------------------------
    def convert_kind(self) -> str | None:
        """'death' when the CONVERT card is the Death Pocket choice (V37), else None (unknown kind: the agent pauses)."""
        res = self.detector.detect(self.grab())
        a = self.detector.anchors.get("convert_death")
        return "death" if a is not None and res.scores.get("convert_death", 0) >= a.min_score else None

    def green_pocket_xy(self) -> tuple[float, float] | None:
        """Screen point of the larger green number tile (0 or 00) on the outer ring of the CONVERT wheel."""
        frame = self.grab()
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        m = ((hsv[..., 0] > 45) & (hsv[..., 0] < 80) & (hsv[..., 1] > 150) & (hsv[..., 2] > 120)).astype("uint8")
        m[:, :400] = 0
        m[:, 1600:] = 0
        m[:120] = 0
        n, _, stats, cen = cv2.connectedComponentsWithStats(m)
        best = None
        for i in range(1, n):
            cx, cy = cen[i]
            r = ((cx - 960) ** 2 + (cy - 540) ** 2) ** 0.5
            if stats[i, 4] > 1500 and r > 340 and (best is None or stats[i, 4] > best[0]):
                best = (stats[i, 4], float(cx), float(cy))
        return None if best is None else (best[1], best[2])

    # --- hands ---------------------------------------------------------------------------------------------------
    def pointer_click(self, x: float, y: float) -> None:
        """Free-cursor click (offer cards, Showdown lever, CUT! buttons). Refused while the game locks the cursor."""
        if self.drv.cursor_locked():
            raise Pause("pointer click requested while the cursor is locked (look mode)")
        self.drv.move(x, y, duration_ms=200)
        time.sleep(0.15)
        self.gov.pace("click")
        self.drv.click(x, y)
        self.log({"kind": "pointer_click", "x": x, "y": y})

    def press(self, key: str, hold_ms: float = 40.0) -> None:
        self.gov.pace("key")
        self.drv.key(key, hold_ms=hold_ms)

    def think(self, kind: str) -> None:
        self.gov.think(kind)

    def wait(self, s: float) -> None:
        self.drv.killswitch.check()
        time.sleep(s)
