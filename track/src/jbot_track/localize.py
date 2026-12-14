"""Where the robot is on the poster: a particle filter in track coordinates.

Each particle is a track pose (s, d, psi), as `trackmap` defines them. Between frames the
particles move by the wheel commands (forward) and by how the bird's-eye picture rotated
(turn); each frame they are weighed by how well the picture's green, dark and white ground
lands on the same colours of the map. Seeing the start line pulls them to it, so the error
along the track cannot grow beyond one lap's drift.

Measured offline on the three laps of h13 (`jbot-track replay`): no jumps along the track, 3.04
laps counted for 3 driven, 75% of frames matched the map well, and s at the pilot's three
start-line crossings was -1.11, -1.00 and -1.30 marker sides (of 39.95), where -0.7 is
expected.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import cv2
import numpy as np
from cv2.typing import MatLike
from numpy.typing import NDArray

from jbot_racing_wire import DriveRecord
from jbot_track.ground import IMAGE_SIZE, BirdsEye
from jbot_track.perception import dark_mask, green_mask
from jbot_track.trackmap import PIXELS_PER_SIDE, TrackMap

_PARTICLES: Final = 500
_GAIN: Final = 6.0
"""A particle's weight is exp(_GAIN * score)."""
_SIGMA: Final = 0.06
"""How far, marker sides, a seen pixel may land from its colour on the map and still count."""
_POINTS: Final = {"green": 200, "dark": 100, "white": 200}

_DEADBAND: Final = 0.07
# From h13's three laps: 39.95 marker sides per 1.90 duty-seconds above the deadband, and a
# full turn per 0.48 duty-seconds of wheel difference.
_SIDES_PER_DUTY_S: Final = 39.95 / 1.90
_RADIANS_PER_DUTY_S: Final = 2 * np.pi / 0.48
# The pilot calls a start line while the checker lies 0.35-1.1 ahead of the robot.
# Unmeasured; at the crossings the estimate sits about 0.4 behind this.
_LINE_SEEN_AHEAD: Final = 0.7
_LINE_TRUSTED_WITHIN: Final = 8.0
"""Marker sides; a start line seen farther than this from where we think we are is ignored."""
_RELAX: Final = 0.8
"""Per frame, the heading error kept: the pilot steers it back along the road."""

_VIEW: Final = BirdsEye(x_range=(-1.6, 1.6), z_range=(0.35, 2.4), pixels_per_side=30)
_ODOMETRY: Final = BirdsEye(x_range=(-1.4, 1.4), z_range=(0.35, 2.2), pixels_per_side=50)
_ECC_STOP: Final = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-5)
_ECC_MIN: Final = 0.6


@dataclass(frozen=True)
class Estimate:
    s: float
    d: float
    psi: float
    x: float
    y: float
    heading: float
    """Map pose: pixels and radians, as `trackmap` defines them."""
    fit: float
    """Score of the estimate against the frame; above about 1.6 is a good match, below 1.2
    a poor one."""


def wheel_motion(drives: Sequence[DriveRecord], start: float, end: float) -> tuple[float, float]:
    """Forward travel, marker sides, and turn, radians to the right, that the motor duties in
    `drives` (ordered by time) give between times `start` and `end`."""
    forward = turn = 0.0
    for drive, after in zip(drives, [*drives[1:], None], strict=False):
        until = after.t if after is not None else end
        span = min(until, end) - max(drive.t, start)
        if span <= 0:
            continue
        left, right = _above_deadband(drive.left), _above_deadband(drive.right)
        forward += (left + right) / 2 * span
        turn += (left - right) * span
    return forward * _SIDES_PER_DUTY_S, turn * _RADIANS_PER_DUTY_S


def _above_deadband(duty: float) -> float:
    return float(np.sign(duty) * max(0.0, abs(duty) - _DEADBAND))


class Localizer:
    """Feed it every frame in order with `step`. Starts on the start line."""

    def __init__(self, track: TrackMap, seed: int = 0) -> None:
        self.track = track
        self._rng = np.random.default_rng(seed)
        n = _PARTICLES
        self._particles: NDArray[np.float64] = np.stack(
            [
                self._rng.normal(-0.3, 0.2, n) % track.loop,
                self._rng.normal(0, 0.1, n),
                self._rng.normal(0, 0.1, n),
            ],
            1,
        )
        self._feature: NDArray[np.float32] | None = None
        valid = _ODOMETRY.warp(np.full(IMAGE_SIZE[::-1], 255, np.uint8), nearest=True)
        self._odometry_valid = cv2.erode(np.asarray(valid), np.ones((7, 7), np.uint8))

    def step(self, bgr: MatLike, forward: float, wheel_turn: float, start_line: bool) -> Estimate:
        """`forward` and `wheel_turn` are `wheel_motion` since the last frame; `start_line` is
        the pilot's vote for this frame."""
        feature = _odometry_feature(bgr)
        if self._feature is not None:
            turn = self._picture_turn(self._feature, feature)
            self._move(forward, wheel_turn if turn is None else turn)
        self._feature = feature
        seen = self._observe(bgr)
        if start_line:
            self._pull_to_start_line()
        scores = self._score(self._particles, seen)
        if start_line:
            scores -= 0.5 * (self._gap_to_line() / 0.4) ** 2 / _GAIN
        weights = np.exp(_GAIN * (scores - scores.max()))
        weights /= weights.sum()
        estimate = self._estimate(weights)
        fit = float(self._score(estimate[None], seen)[0])
        if 1 / np.sum(weights**2) < _PARTICLES / 2:
            self._resample(weights)
        s, d, psi = (float(v) for v in estimate)
        x, y, heading = (float(v) for v in self.track.to_map(estimate[None])[0])
        return Estimate(s=s, d=d, psi=psi, x=x, y=y, heading=heading, fit=fit)

    def _move(self, forward: float, turn: float) -> None:
        p, rng, n = self._particles, self._rng, _PARTICLES
        ahead = forward + rng.normal(0, 0.005 + 0.08 * abs(forward), n)
        right = rng.normal(0, 0.01, n)
        turned = turn + rng.normal(0, np.radians(1.0) + 0.15 * abs(turn), n)
        along = ahead * np.cos(p[:, 2]) - right * np.sin(p[:, 2])
        across = ahead * np.sin(p[:, 2]) + right * np.cos(p[:, 2])
        bend = self.track.curvature(p[:, 0]) * along
        p[:, 2] = np.clip(_RELAX * p[:, 2] + turned - bend, -1.0, 1.0)
        p[:, 0] = (p[:, 0] + along) % self.track.loop
        p[:, 1] = np.clip(p[:, 1] + across, -0.6, 0.6)

    def _gap_to_line(self) -> NDArray[np.float64]:
        loop = self.track.loop
        return (self._particles[:, 0] - (loop - _LINE_SEEN_AHEAD) + loop / 2) % loop - loop / 2

    def _pull_to_start_line(self) -> None:
        if np.median(np.abs(self._gap_to_line())) > _LINE_TRUSTED_WITHIN:
            return
        n, rng = _PARTICLES // 10, self._rng
        fresh = np.stack(
            [
                rng.normal(self.track.loop - _LINE_SEEN_AHEAD, 0.25, n) % self.track.loop,
                rng.normal(0, 0.15, n),
                rng.normal(0, 0.15, n),
            ],
            1,
        )
        self._particles[rng.choice(_PARTICLES, n, replace=False)] = fresh

    def _estimate(self, weights: NDArray[np.float64]) -> NDArray[np.float64]:
        """Weighted mean of the particles within a marker side (along the track) of the
        heaviest, so a second cluster elsewhere does not drag it between the two."""
        loop, p = self.track.loop, self._particles
        best = p[np.argmax(weights)]
        along: NDArray[np.float64] = (p[:, 0] - best[0] + loop / 2) % loop - loop / 2
        near: NDArray[np.float64] = weights * (np.abs(along) < 1.0)
        near /= near.sum()
        mean = near @ np.stack([along, p[:, 1], p[:, 2]], 1)
        mean[0] = (best[0] + mean[0]) % loop
        return mean

    def _resample(self, weights: NDArray[np.float64]) -> None:
        positions = (self._rng.random() + np.arange(_PARTICLES)) / _PARTICLES
        chosen = np.minimum(np.searchsorted(np.cumsum(weights), positions), _PARTICLES - 1)
        self._particles = self._particles[chosen]

    def _observe(self, bgr: MatLike) -> dict[str, NDArray[np.float64]]:
        """Ground points (x right, z ahead; marker sides) of each colour in the picture."""
        view = _VIEW.warp(bgr)
        seen = np.asarray(_VIEW.warp(np.full(IMAGE_SIZE[::-1], 255, np.uint8), nearest=True)) > 0
        hsv = cv2.cvtColor(view, cv2.COLOR_BGR2HSV)
        green = np.asarray(green_mask(view)) > 0
        dark = np.asarray(dark_mask(view)) > 0
        white = (hsv[..., 1] < 50) & (hsv[..., 2] > 150) & ~green & ~dark
        points: dict[str, NDArray[np.float64]] = {}
        for name, mask in (("green", green), ("dark", dark), ("white", white)):
            rows, columns = np.nonzero(mask & seen)
            if len(rows) > _POINTS[name]:
                pick = self._rng.choice(len(rows), _POINTS[name], replace=False)
                rows, columns = rows[pick], columns[pick]
            x = columns / _VIEW.pixels_per_side + _VIEW.x_range[0]
            z = _VIEW.z_range[1] - rows / _VIEW.pixels_per_side
            points[name] = np.stack([x, z], 1)
        return points

    def _score(
        self, track_poses: NDArray[np.float64], seen: dict[str, NDArray[np.float64]]
    ) -> NDArray[np.float64]:
        t = self.track
        distances = {"green": t.to_green, "dark": t.to_dark, "white": t.to_white}
        height, width = t.to_green.shape
        poses = t.to_map(track_poses)
        cos, sin = np.cos(poses[:, 2:3]), np.sin(poses[:, 2:3])
        total = np.zeros(len(poses))
        for name, points in seen.items():
            if len(points) < 10:
                continue
            x, z = points[:, 0], points[:, 1]
            mx = poses[:, :1] + (z * cos - x * sin) * PIXELS_PER_SIDE
            my = poses[:, 1:2] + (z * sin + x * cos) * PIXELS_PER_SIDE
            inside = (mx >= 0) & (mx < width) & (my >= 0) & (my < height)
            columns = np.clip(mx, 0, width - 1).astype(np.intp)
            rows = np.clip(my, 0, height - 1).astype(np.intp)
            off = np.where(inside, distances[name][rows, columns], 1.0)
            total += np.exp(-0.5 * (off / _SIGMA) ** 2).mean(1)
        off_road = np.abs(track_poses[:, 1])
        return total - 3.0 * np.maximum(0.0, off_road - 0.5)

    def _picture_turn(
        self, before: NDArray[np.float32], after: NDArray[np.float32]
    ) -> float | None:
        """How far the robot turned right between two odometry features, or None when they
        do not align."""
        try:
            match, warp = cv2.findTransformECC(
                before,
                after,
                np.eye(2, 3, dtype=np.float32),
                cv2.MOTION_EUCLIDEAN,
                _ECC_STOP,
                self._odometry_valid,
                5,
            )
        except cv2.error:
            return None
        if match < _ECC_MIN:
            return None
        # The warp maps the new view into the old. Its angle is the robot's turn: the ground
        # turns the other way under the robot, and the view's rows run against z, a mirror.
        return float(np.arctan2(warp[0, 1], warp[0, 0]))


def _odometry_feature(bgr: MatLike) -> NDArray[np.float32]:
    view = _ODOMETRY.warp(bgr)
    green = np.asarray(green_mask(view), np.float32)
    dark = np.asarray(dark_mask(view), np.float32)
    return np.asarray(cv2.GaussianBlur((0.6 * green + dark) / 255, (0, 0), 3), np.float32)
