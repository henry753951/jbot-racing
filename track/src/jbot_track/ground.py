"""Where the racer's camera sees the ground.

Ground coordinates are in marker sides: the side length of the ArUco markers printed on the
poster. x points right and z forward, both from the point on the ground below the camera;
the ground is flat. Image coordinates are pixels (u right, v down) of the racer's corrected
picture: undistorted, 640x480.
"""

from dataclasses import dataclass
from functools import cached_property
from typing import Final

import cv2
import numpy as np
from cv2.typing import MatLike
from numpy.typing import ArrayLike, NDArray

IMAGE_SIZE: Final = (640, 480)

# The racer's corrected pinhole matrix (`CameraCorrection.camera_matrix`), which equals the
# calibrated one because the correction crops with alpha=0.
CAMERA_MATRIX: Final = np.array(
    [[317.67, 0.0, 306.75], [0.0, 318.83, 231.21], [0.0, 0.0, 1.0]], np.float64
)

# The lab measurement (DICT_4X4_50 markers, solvePnP IPPE_SQUARE at four distances) gave
# 34.3-35.6 degrees and height 0.86-0.94; the frames in tests/frames were taken at 35.0, 0.90.
# After the camera was moved and set back on 2026-12-14, the straight road at the start line put
# it at 34.5 (its inner green edges meet at 34.8, a method that read 35.9 on the lab pose) and
# the road as wide as in the lab at height 0.90. Roll is taken as zero.
PITCH_DEG = 34.5
"""Optical axis below the horizontal, degrees."""
HEIGHT = 0.90
"""Camera centre above the ground, marker sides."""


def ground_to_image(x: ArrayLike, z: ArrayLike) -> NDArray[np.float64]:
    """Pixels (..., 2) as (u, v) of ground points `x`, `z` (marker sides). Points behind the
    camera's image plane give meaningless pixels; the caller keeps z above about 0.3."""
    x_ground = np.asarray(x, np.float64)
    z_ground = np.asarray(z, np.float64)
    pitch = np.radians(PITCH_DEG)
    y_camera = HEIGHT * np.cos(pitch) - z_ground * np.sin(pitch)
    z_camera = HEIGHT * np.sin(pitch) + z_ground * np.cos(pitch)
    u = CAMERA_MATRIX[0, 2] + CAMERA_MATRIX[0, 0] * x_ground / z_camera
    v = CAMERA_MATRIX[1, 2] + CAMERA_MATRIX[1, 1] * y_camera / z_camera
    return np.stack([u, v], -1)


def image_to_ground(u: ArrayLike, v: ArrayLike) -> NDArray[np.float64]:
    """Ground points (..., 2) as (x, z) in marker sides seen at pixels `u`, `v`; NaN for
    pixels at or above the horizon."""
    pitch = np.radians(PITCH_DEG)
    ray_x = (np.asarray(u, np.float64) - CAMERA_MATRIX[0, 2]) / CAMERA_MATRIX[0, 0]
    ray_y = (np.asarray(v, np.float64) - CAMERA_MATRIX[1, 2]) / CAMERA_MATRIX[1, 1]
    down = ray_y * np.cos(pitch) + np.sin(pitch)
    with np.errstate(divide="ignore", invalid="ignore"):
        scale = np.where(down > 0, HEIGHT / down, np.nan)
    return np.stack([scale * ray_x, scale * (np.cos(pitch) - ray_y * np.sin(pitch))], -1)


@dataclass(frozen=True)
class BirdsEye:
    """A top-down picture of the ground rectangle `x_range` x `z_range` (marker sides) at
    `pixels_per_side` pixels per marker side. Its row 0 is the far edge, `z_range[1]`."""

    x_range: tuple[float, float]
    z_range: tuple[float, float]
    pixels_per_side: int

    @cached_property
    def size(self) -> tuple[int, int]:
        """Width and height in pixels."""
        return (
            round((self.x_range[1] - self.x_range[0]) * self.pixels_per_side),
            round((self.z_range[1] - self.z_range[0]) * self.pixels_per_side),
        )

    @cached_property
    def homography(self) -> NDArray[np.float64]:
        """Camera pixels to bird's-eye pixels."""
        (left, right), (near, far) = self.x_range, self.z_range
        corners = ground_to_image([left, right, right, left], [far, far, near, near])
        width, height = self.size
        target = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
        return np.asarray(
            cv2.getPerspectiveTransform(corners.astype(np.float32), target), np.float64
        )

    def to_pixels(self, x: ArrayLike, z: ArrayLike) -> NDArray[np.float64]:
        """Bird's-eye pixels (..., 2) as (column, row) of ground points `x`, `z`."""
        column = (np.asarray(x, np.float64) - self.x_range[0]) * self.pixels_per_side
        row = (self.z_range[1] - np.asarray(z, np.float64)) * self.pixels_per_side
        return np.stack([column, row], -1)

    def warp(self, image: MatLike, nearest: bool = False) -> MatLike:
        """`image`, a corrected camera picture or a mask of one, seen from above. `nearest`
        keeps a mask binary."""
        return cv2.warpPerspective(
            image,
            self.homography,
            self.size,
            flags=cv2.INTER_NEAREST if nearest else cv2.INTER_LINEAR,
        )
