"""First-person camera model (PLAN.md v4 §5.2).

Mouse counts map to camera angles linearly with no acceleration (measured: turn-and-return residual 0 px).
Screen points map to angles through a pinhole projection, so turning by a *linear* pixel→count gain over-turns
for points far from the centre. This module converts a screen point into the exact relative (yaw, pitch) turn.

Calibration (2026-11-27, Mouse Sensitivity 50, FOV 60, 1920x1080): 0.823 px/count (x), 0.845 px/count (y) near
the centre. With a vertical FOV of 60° the focal length is 540 / tan(30°) ≈ 935.3 px, so the angular gains are
0.823/935.3 rad/count (yaw) and 0.845/935.3 rad/count (pitch).
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class CameraModel:
    width: int = 1920
    height: int = 1080
    vfov_deg: float = 60.0
    px_per_count_x: float = 0.823  # measured near the centre
    px_per_count_y: float = 0.845

    @property
    def f(self) -> float:
        return (self.height / 2) / math.tan(math.radians(self.vfov_deg) / 2)

    @property
    def rad_per_count_yaw(self) -> float:
        return self.px_per_count_x / self.f

    @property
    def rad_per_count_pitch(self) -> float:
        return self.px_per_count_y / self.f

    def turn_to(self, u: float, v: float, pitch_rad: float = 0.0) -> tuple[float, float]:
        """Relative (d_yaw, d_pitch) in radians that puts screen point (u, v) under the centre crosshair.

        pitch_rad is the current camera pitch (positive = looking up). With pitch 0 the result is exact for a
        level camera; when the pitch is known (from pose tracking) the yaw/pitch coupling is handled too.
        Positive d_yaw = turn right, positive d_pitch = turn down (screen y grows downward).
        """
        x = (u - self.width / 2) / self.f
        y = -(v - self.height / 2) / self.f  # camera up
        z = 1.0
        c, s = math.cos(pitch_rad), math.sin(pitch_rad)
        yw, zw = y * c + z * s, -y * s + z * c  # rotate the ray into a level frame
        d_yaw = math.atan2(x, zw)
        target_pitch = math.atan2(yw, math.hypot(x, zw))
        return d_yaw, -(target_pitch - pitch_rad)

    def counts_to(self, u: float, v: float, pitch_rad: float = 0.0) -> tuple[int, int]:
        """Relative mouse counts (dx, dy) that put screen point (u, v) under the crosshair."""
        d_yaw, d_pitch = self.turn_to(u, v, pitch_rad)
        return round(d_yaw / self.rad_per_count_yaw), round(d_pitch / self.rad_per_count_pitch)

    def project(self, d_yaw: float, d_pitch: float, pitch_rad: float = 0.0) -> tuple[float, float]:
        """Inverse of turn_to: where a direction (d_yaw, d_pitch relative to the view) appears on screen."""
        tp = pitch_rad - d_pitch
        xw, yw, zw = math.cos(tp) * math.sin(d_yaw), math.sin(tp), math.cos(tp) * math.cos(d_yaw)
        c, s = math.cos(pitch_rad), math.sin(pitch_rad)
        y, z = yw * c - zw * s, yw * s + zw * c  # back into the camera frame
        return self.width / 2 + self.f * xw / z, self.height / 2 - self.f * y / z
