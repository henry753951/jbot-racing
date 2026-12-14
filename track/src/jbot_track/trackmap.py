"""The poster as a map: a top-down picture in marker-side units and its centreline.

Map coordinates are picture pixels, x right and y down, `PIXELS_PER_SIDE` to a marker side. A
heading is the angle of the forward direction in that frame, so a positive turn is to the
right. Track coordinates are (s, d, psi): s marker sides driven along the centreline since the
start line, d the offset to the right of the driving direction, psi the heading relative to
the driving direction, positive to the right. The robot drives the poster anticlockwise: from
the start line rightwards along the bottom straight, then up the right side.

The picture was rectified from a photograph of the poster with ArUco markers 2, 4 and 5 (fit
RMS 1.5 px) and the centreline fitted through its 55 dashes.
"""

import json
from dataclasses import dataclass
from importlib.resources import files
from typing import Final

import cv2
import numpy as np
from cv2.typing import MatLike
from numpy.typing import NDArray

from jbot_track.perception import dark_mask, green_mask

PIXELS_PER_SIDE: Final = 100


@dataclass(frozen=True)
class TrackMap:
    picture: NDArray[np.uint8]
    x: NDArray[np.float64]
    y: NDArray[np.float64]
    s: NDArray[np.float64]
    loop: float
    """Length of the closed centreline, marker sides."""
    heading: NDArray[np.float64]
    to_green: NDArray[np.float32]
    to_dark: NDArray[np.float32]
    to_white: NDArray[np.float32]
    """Distance, marker sides, from each map pixel to the nearest pixel of that kind."""

    def index(self, s: NDArray[np.float64]) -> NDArray[np.intp]:
        return np.searchsorted(self.s, s % self.loop, side="right") - 1

    def to_map(self, track: NDArray[np.float64]) -> NDArray[np.float64]:
        """(N, 3) track poses (s, d, psi) as (N, 3) map poses (x, y, heading)."""
        i = self.index(track[:, 0])
        heading = self.heading[i]
        offset = track[:, 1] * PIXELS_PER_SIDE
        return np.stack(
            [
                self.x[i] - np.sin(heading) * offset,
                self.y[i] + np.cos(heading) * offset,
                heading + track[:, 2],
            ],
            1,
        )

    def curvature(self, s: NDArray[np.float64], ahead: float = 0.05) -> NDArray[np.float64]:
        """The centreline's turn rate, radians per marker side, positive to the right."""
        turn = self.heading[self.index(s + ahead)] - self.heading[self.index(s)]
        return ((turn + np.pi) % (2 * np.pi) - np.pi) / ahead


def load_poster() -> TrackMap:
    root = files("jbot_track") / "maps"
    raw = np.frombuffer((root / "poster.jpg").read_bytes(), np.uint8)
    picture = np.asarray(cv2.imdecode(raw, cv2.IMREAD_COLOR), np.uint8)
    points = np.array(json.loads((root / "poster.json").read_text())["centreline"], np.float64)
    x, y = points[:, 0], points[:, 1]
    step = np.hypot(np.diff(x, append=x[0]), np.diff(y, append=y[0])) / PIXELS_PER_SIDE
    s = np.concatenate([[0.0], np.cumsum(step[:-1])])
    heading = np.arctan2(np.roll(y, -1) - np.roll(y, 1), np.roll(x, -1) - np.roll(x, 1))

    green = np.asarray(green_mask(picture))
    dark = np.asarray(dark_mask(picture))
    white = np.where((green == 0) & (dark == 0), 255, 0).astype(np.uint8)
    # Specks of paper between a dash's pixels are not road.
    white = np.asarray(cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)))
    return TrackMap(
        picture=picture,
        x=x,
        y=y,
        s=s,
        loop=float(s[-1] + step[-1]),
        heading=heading,
        to_green=_distance_to(green),
        to_dark=_distance_to(dark),
        to_white=_distance_to(white),
    )


def _distance_to(mask: MatLike) -> NDArray[np.float32]:
    inverted = np.asarray(255 - np.asarray(mask), np.uint8)
    distance = np.asarray(cv2.distanceTransform(inverted, cv2.DIST_L2, 5), np.float32)
    return (distance / PIXELS_PER_SIDE).astype(np.float32)
