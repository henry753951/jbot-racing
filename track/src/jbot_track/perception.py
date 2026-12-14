"""Finding the road in a corrected camera picture (BGR, 640x480) by voting on arcs.

The road is white between two green edge bands, with a dashed black centre line. Each
candidate is a circular arc that starts at the robot heading straight ahead; it scores by how
far it stays from green and how close it runs to the dashes, both measured on the ground in
the bird's-eye view. Ground units and axes are those of `jbot_track.ground`.
"""

from dataclasses import dataclass
from typing import Final

import cv2
import numpy as np
from cv2.typing import MatLike
from numpy.typing import NDArray

from jbot_track.ground import IMAGE_SIZE, BirdsEye

CURVATURES: Final = np.linspace(-3.0, 3.0, 61)
"""Candidate curvatures, 1 / marker side; positive turns right."""

VIEW: Final = BirdsEye(x_range=(-2.0, 2.0), z_range=(0.3, 3.3), pixels_per_side=60)

ROAD_HALF_WIDTH: Final = 0.45
"""Clear ground beyond this, marker sides, earns an arc nothing more."""
# The camera's view of the ground starts at about this distance.
_ARC_START: Final = 0.35
_ARC_STEP: Final = 0.05
# Closer to green than this is a hit that ends the arc; but not before this far along, where a
# robot that has drifted towards an edge must still be able to steer away from it.
_HIT_DISTANCE: Final = 0.1
_HIT_FROM: Final = 0.6
_DASH_WEIGHT: Final = 1.0
_DASH_REACH: Final = 0.35
_MIN_DASH_PIXELS: Final = 30
# Where the lateral offset is read: the stretch of ground just ahead of the robot.
_NEAR: Final = (0.35, 0.9)
_MIN_NEAR_DASH_PIXELS: Final = 15


def green_mask(bgr: MatLike) -> MatLike:
    """255 where the picture shows the green edge bands, else 0."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (25, 40, 40), (95, 255, 255))
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))


def dash_mask(bgr: MatLike) -> MatLike:
    """255 on the centre-line dashes, else 0: dark blobs that are solid and elongated, which
    leaves out the ArUco markers (they have holes). Checker squares of the start line pass
    when perspective flattens them, unless they touch each other; far dashes that perspective
    shortens below 1.5 times their width are lost."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    dark = cv2.inRange(hsv, (0, 0, 0), (180, 90, 85))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(dark)
    keep = np.zeros(count, bool)
    for label in range(1, count):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if not 12 <= area <= 6000:
            continue
        left, top, box_width, box_height = (int(v) for v in stats[label, :4])
        box = labels[top : top + box_height, left : left + box_width] == label
        rows, columns = np.nonzero(box)
        points = np.column_stack((columns + left, rows + top)).astype(np.float32)
        (_, centre_y), (width, height), _ = cv2.minAreaRect(points)
        if min(width, height) < 1:
            continue
        solid = area / (width * height) > 0.6
        elongated = max(width, height) / min(width, height) >= 1.5
        # The top rows are the room beyond the poster.
        keep[label] = solid and elongated and centre_y > 60
    return (keep[np.asarray(labels, np.intp)] * 255).astype(np.uint8)


@dataclass(frozen=True, eq=False)
class Vote:
    """The winning arc of one picture."""

    curvature: float
    """1 / marker side, positive turns right."""
    quality: float
    """The winner's score: clearance from green, 0 to 1, plus its dash support."""
    best_dash: float
    """The winner's dash support, 0 to 1. About 0 means it runs where there are no dashes,
    such as the white island inside a U-turn: the wrong corridor."""
    lateral: float | None
    """Median x of the dashes just ahead, marker sides; None when too few are seen."""
    scores: NDArray[np.float64]
    """Every candidate's score, in the order of `CURVATURES`."""


class ArcVoter:
    """Scores every arc of `CURVATURES`, `length` marker sides long, on one picture.

    `unknown` is the clearance credited to an arc's points outside the camera's view, in
    marker sides: low makes the voter prefer arcs it can see.
    """

    def __init__(self, length: float, unknown: float) -> None:
        self.unknown = unknown
        self.distances = np.arange(_ARC_START, length + 1e-9, _ARC_STEP)
        xs: list[NDArray[np.float64]] = []
        zs: list[NDArray[np.float64]] = []
        for curvature in CURVATURES:
            if abs(curvature) < 1e-6:
                xs.append(np.zeros_like(self.distances))
                zs.append(self.distances)
            else:
                xs.append((1 - np.cos(curvature * self.distances)) / curvature)
                zs.append(np.sin(curvature * self.distances) / curvature)
        pixels = np.round(VIEW.to_pixels(np.array(xs), np.array(zs))).astype(np.intp)
        width, height = VIEW.size
        self.columns = np.clip(pixels[..., 0], 0, width - 1)
        self.rows = np.clip(pixels[..., 1], 0, height - 1)
        in_view = (
            (pixels[..., 0] >= 0)
            & (pixels[..., 0] < width)
            & (pixels[..., 1] >= 0)
            & (pixels[..., 1] < height)
        )
        visible = np.asarray(VIEW.warp(np.full(IMAGE_SIZE[::-1], 255, np.uint8), nearest=True)) > 0
        self._seen: NDArray[np.bool_] = in_view & visible[self.rows, self.columns]

    def vote(self, bgr: MatLike, previous: float | None = None, smooth: float = 0.0) -> Vote:
        """The best arc in `bgr`, a corrected picture. With `previous`, the last curvature,
        each arc loses `smooth` per unit of curvature it differs by. Raises ValueError for a
        picture that is not 640x480."""
        height, width = bgr.shape[:2]
        if (width, height) != IMAGE_SIZE:
            raise ValueError(f"picture is {width}x{height}, expected {IMAGE_SIZE}")
        seen = self._seen
        green = VIEW.warp(green_mask(bgr), nearest=True)
        to_green = _distance_to(green)[self.rows, self.columns]
        clearance = np.where(seen, np.minimum(to_green, ROAD_HALF_WIDTH), self.unknown)
        hit: NDArray[np.bool_] = (
            seen & (to_green < _HIT_DISTANCE) & (self.distances[None, :] > _HIT_FROM)
        )
        steps = len(self.distances)
        first_hit: NDArray[np.intp] = np.where(hit.any(1), hit.argmax(1), steps)
        alive: NDArray[np.bool_] = np.less(
            np.arange(steps).reshape(1, -1), first_hit.reshape(-1, 1)
        )
        scores: NDArray[np.float64] = np.sum(clearance * alive, axis=1) / (steps * ROAD_HALF_WIDTH)

        dashes = VIEW.warp(dash_mask(bgr), nearest=True)
        near = slice(*(round(VIEW.to_pixels(0.0, z)[1]) for z in reversed(_NEAR)))
        near_columns = np.nonzero(dashes[near] > 0)[1]
        lateral = (
            float(np.median(near_columns) / VIEW.pixels_per_side + VIEW.x_range[0])
            if len(near_columns) > _MIN_NEAR_DASH_PIXELS
            else None
        )
        support: NDArray[np.float64] = np.zeros(len(CURVATURES))
        if int((dashes > 0).sum()) > _MIN_DASH_PIXELS:
            to_dash = _distance_to(dashes)[self.rows, self.columns]
            close = np.clip(1 - to_dash / _DASH_REACH, 0, 1) * seen * alive
            support = np.sum(close, axis=1) / steps
            scores = scores + _DASH_WEIGHT * support
        if previous is not None:
            scores = scores - smooth * np.abs(CURVATURES - previous)
        best = int(np.argmax(scores))
        return Vote(
            curvature=float(CURVATURES[best]),
            quality=float(scores[best]),
            best_dash=float(support[best]),
            lateral=lateral,
            scores=scores,
        )


def draw_vote(bgr: MatLike, voter: ArcVoter, vote: Vote) -> MatLike:
    """The bird's-eye view of `bgr` with every third arc coloured by score (red low, green
    high) and the winner in blue, for looking at what the voter saw."""
    view = VIEW.warp(bgr)
    top = max(float(vote.scores.max()), 1e-6)
    for index in range(0, len(CURVATURES), 3):
        level = int(255 * max(float(vote.scores[index]), 0.0) / top)
        cv2.polylines(view, [_arc_points(voter, index)], False, (0, level, 255 - level), 1)
    best = int(np.argmin(np.abs(CURVATURES - vote.curvature)))
    cv2.polylines(view, [_arc_points(voter, best)], False, (255, 0, 0), 3)
    cv2.putText(view, f"k={vote.curvature:+.2f}", (5, 18), 0, 0.55, (0, 0, 255), 2)
    return view


def _arc_points(voter: ArcVoter, index: int) -> NDArray[np.int32]:
    return np.stack([voter.columns[index], voter.rows[index]], 1).astype(np.int32).reshape(-1, 1, 2)


def _distance_to(mask: MatLike) -> NDArray[np.float64]:
    """Per bird's-eye pixel, the ground distance in marker sides to the nearest set pixel."""
    unset = np.where(mask > 0, 0, 255).astype(np.uint8)
    return np.asarray(cv2.distanceTransform(unset, cv2.DIST_L2, 5), np.float64) / (
        VIEW.pixels_per_side
    )
