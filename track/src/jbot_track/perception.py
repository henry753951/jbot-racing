"""Finding the road in a corrected camera picture (BGR, 640x480) by voting on arcs.

The road is white between two green edge bands, with a dashed black centre line. Each
candidate is a circular arc that starts at the robot heading straight ahead; it scores by how
far it stays from green and how close it runs to the dashes, both measured on the ground in
the bird's-eye view. Ground units and axes are those of `jbot_track.ground`.
"""

from dataclasses import dataclass
from functools import cache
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
_MIN_DASH_PIXELS: Final = 30
# Where the lateral offset is read: the stretch of ground just ahead of the robot.
_NEAR: Final = (0.35, 0.9)
_MIN_NEAR_DASH_PIXELS: Final = 15
# Bird's-eye pixels of a dash: about 20 x 6 near, blurred smaller far off; a checker square is
# about 20 x 20 and not elongated.
_DASH_AREA: Final = (25, 400)
_DASH_ELONGATION: Final = 1.8
_DASH_MIN_WIDTH: Final = 3.0
# The start line: dark covers this share of the road just ahead (a dash about 0.05, the
# checker squares about 0.45; the floor beyond the poster, nearly all of it).
_LINE_DARK: Final = (0.25, 0.7)
_LINE_Z: Final = (0.35, 1.1)
_LINE_X: Final = (-0.5, 0.5)


def green_mask(bgr: MatLike) -> MatLike:
    """255 where the picture shows the green edge bands, else 0."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (25, 40, 40), (95, 255, 255))
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))


def ground_view(bgr: MatLike) -> MatLike:
    """`bgr`, a corrected camera picture, seen from above as `VIEW`; ground the camera does not
    see is white, so it reads as neither green nor dark."""
    return cv2.warpPerspective(
        bgr, VIEW.homography, VIEW.size, flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255)
    )


GROUND_CELL: Final = 6
"""Pixels of `VIEW` per side of a `ground_cells` cell: a tenth of a marker side."""


def ground_cells(bgr: MatLike) -> tuple[str, int, int]:
    """The ground ahead in `bgr`, a corrected camera picture, as `VIEW` cut into cells of
    `GROUND_CELL` pixels: a string of one character per cell, row by row from the farthest
    row, each left to right ('.' white, 'g' green, 'd' dark, ' ' not seen), with the number
    of cells across and deep. A cell takes the class most of its seen pixels have, green and
    dark winning from a third of them, as thin lines would vanish otherwise."""
    view = ground_view(bgr)
    width, height = VIEW.size
    wide, deep = width // GROUND_CELL, height // GROUND_CELL

    def share(mask: MatLike) -> NDArray[np.float64]:
        pixels = (np.asarray(mask)[: deep * GROUND_CELL, : wide * GROUND_CELL] > 0).astype(float)
        return pixels.reshape(deep, GROUND_CELL, wide, GROUND_CELL).mean(axis=(1, 3))

    seen, green, dark = share(_visible()), share(green_mask(view)), share(dark_mask(view))
    classes = np.full((deep, wide), ".")
    classes[green >= seen / 3] = "g"
    classes[dark >= seen / 3] = "d"
    classes[seen < 0.5] = " "
    return "".join(classes.ravel()), wide, deep


@cache
def _visible() -> MatLike:
    return VIEW.warp(np.full(IMAGE_SIZE[::-1], 255, np.uint8), nearest=True)


def dash_mask(view: MatLike) -> MatLike:
    """255 on the centre-line dashes of `view`, a `ground_view`, else 0: dark blobs that are
    solid and elongated on the ground, as a dash is (about 0.35 x 0.1 marker sides). That
    leaves out the ArUco markers (they have holes) and the start line's checker squares
    (square, or a solid block when they touch)."""
    return _dashes_in(dark_mask(view))


def dark_mask(view: MatLike) -> MatLike:
    """255 where `view` is dark enough to be a dash, a checker square or a marker, else 0."""
    return cv2.inRange(cv2.cvtColor(view, cv2.COLOR_BGR2HSV), (0, 0, 0), (180, 90, 85))


def _dashes_in(dark: MatLike) -> MatLike:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(dark)
    keep = np.zeros(count, bool)
    for label in range(1, count):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if not _DASH_AREA[0] <= area <= _DASH_AREA[1]:
            continue
        left, top, box_width, box_height = (int(v) for v in stats[label, :4])
        box = labels[top : top + box_height, left : left + box_width] == label
        rows, columns = np.nonzero(box)
        points = np.column_stack((columns, rows)).astype(np.float32)
        _, (width, height), _ = cv2.minAreaRect(points)
        # Thinner than a dash, such as a sliver of a checker square at the edge of the view.
        if min(width, height) < _DASH_MIN_WIDTH:
            continue
        solid = area / (width * height) > 0.6
        elongated = max(width, height) / min(width, height) >= _DASH_ELONGATION
        keep[label] = solid and elongated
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
    start_line: bool
    """The start line's checker squares cover the road just ahead."""
    scores: NDArray[np.float64]
    """Every candidate's score, in the order of `CURVATURES`."""


class ArcVoter:
    """Scores every arc of `CURVATURES`, `length` marker sides long, on one picture.

    `unknown` is the clearance credited to an arc's points outside the camera's view, in
    marker sides: low makes the voter prefer arcs it can see. An arc point within `reach`
    marker sides of a dash supports the arc, the more the closer: a wider reach lets the arc
    cut inside a corner instead of tracing the centre line.
    """

    def __init__(self, length: float, unknown: float, reach: float = 0.35) -> None:
        self.unknown = unknown
        self.reach = reach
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
        self._arc_columns: NDArray[np.intp] = pixels[..., 0]
        self._rows_in_view: NDArray[np.bool_] = (pixels[..., 1] >= 0) & (pixels[..., 1] < height)
        self._visible: NDArray[np.bool_] = visible

    def vote(
        self,
        bgr: MatLike,
        previous: float | None = None,
        smooth: float = 0.0,
        offset: float = 0.0,
    ) -> Vote:
        """The best arc in `bgr`, a corrected picture. With `previous`, the last curvature,
        each arc loses `smooth` per unit of curvature it differs by. With `offset`, marker
        sides, the arcs are scored as if the road lay that far to the left of where it is, so
        the best one settles the robot `offset` to the right of the road's middle. Raises
        ValueError for a picture that is not 640x480."""
        height, width = bgr.shape[:2]
        if (width, height) != IMAGE_SIZE:
            raise ValueError(f"picture is {width}x{height}, expected {IMAGE_SIZE}")
        seen, columns = self._seen, self.columns
        if offset:
            view_width = VIEW.size[0]
            shifted = self._arc_columns - round(offset * VIEW.pixels_per_side)
            columns = np.clip(shifted, 0, view_width - 1)
            seen = (
                self._rows_in_view
                & (shifted >= 0)
                & (shifted < view_width)
                & self._visible[self.rows, columns]
            )
        view = ground_view(bgr)
        green = green_mask(view)
        to_green = _distance_to(green)[self.rows, columns]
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

        dark = dark_mask(view)
        dashes = _dashes_in(dark)
        line_rows = slice(*(round(VIEW.to_pixels(0.0, z)[1]) for z in reversed(_LINE_Z)))
        line_columns = slice(*(round(VIEW.to_pixels(x, 0.0)[0]) for x in _LINE_X))
        line_dark = float(np.mean(dark[line_rows, line_columns] > 0))
        start_line = _LINE_DARK[0] < line_dark < _LINE_DARK[1]
        near = slice(*(round(VIEW.to_pixels(0.0, z)[1]) for z in reversed(_NEAR)))
        near_columns = np.nonzero(dashes[near] > 0)[1]
        lateral = (
            float(np.median(near_columns) / VIEW.pixels_per_side + VIEW.x_range[0])
            if len(near_columns) > _MIN_NEAR_DASH_PIXELS
            else None
        )
        support: NDArray[np.float64] = np.zeros(len(CURVATURES))
        if int((dashes > 0).sum()) > _MIN_DASH_PIXELS:
            to_dash = _distance_to(dashes)[self.rows, columns]
            close = np.clip(1 - to_dash / self.reach, 0, 1) * seen * alive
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
            start_line=start_line,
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
