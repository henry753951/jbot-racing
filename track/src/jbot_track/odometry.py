"""How the robot moved between two camera pictures, from the printed ground."""

from typing import Final

import cv2
import numpy as np
from cv2.typing import MatLike
from numpy.typing import NDArray

from jbot_track.ground import IMAGE_SIZE, BirdsEye
from jbot_track.perception import dark_mask, green_mask

_ODOMETRY: Final = BirdsEye(x_range=(-1.4, 1.4), z_range=(0.35, 2.2), pixels_per_side=50)
_ECC_STOP: Final = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-5)
_ECC_MIN: Final = 0.6


class PictureOdometry:
    """How the robot moved between two camera pictures, from how the printed ground moved
    under it in a bird's-eye view: the green and dark print, blurred, aligned by ECC. Needs
    print in view; plain white does not move visibly."""

    def __init__(self) -> None:
        valid = _ODOMETRY.warp(np.full(IMAGE_SIZE[::-1], 255, np.uint8), nearest=True)
        self._valid = cv2.erode(np.asarray(valid), np.ones((7, 7), np.uint8))
        # The robot's own place, in the view's pixels.
        self._robot = np.array(_ODOMETRY.to_pixels(0.0, 0.0), np.float64)

    def feature(self, bgr: MatLike) -> NDArray[np.float32]:
        """What `motion` compares, for `bgr`, a corrected camera picture."""
        return _odometry_feature(bgr)

    def motion(
        self, before: NDArray[np.float32], after: NDArray[np.float32]
    ) -> tuple[float, float] | None:
        """Forward travel, marker sides, and turn, radians to the right, between two
        features, or None when they do not align."""
        try:
            match, warp = cv2.findTransformECC(
                before,
                after,
                np.eye(2, 3, dtype=np.float32),
                cv2.MOTION_EUCLIDEAN,
                _ECC_STOP,
                self._valid,
                5,
            )
        except cv2.error:
            return None
        if match < _ECC_MIN:
            return None
        # The warp takes a place in the old view to where it lies in the new one. Ground the
        # robot drove onto slides down the view, towards the robot. Its angle is the robot's
        # turn: the ground turns the other way under the robot, and the view's rows run
        # against z, a mirror.
        moved = warp[:, :2].astype(np.float64) @ self._robot + warp[:, 2] - self._robot
        forward = float(moved[1]) / _ODOMETRY.pixels_per_side
        return forward, float(np.arctan2(warp[0, 1], warp[0, 0]))


def _odometry_feature(bgr: MatLike) -> NDArray[np.float32]:
    view = _ODOMETRY.warp(bgr)
    green = np.asarray(green_mask(view), np.float32)
    dark = np.asarray(dark_mask(view), np.float32)
    return np.asarray(cv2.GaussianBlur((0.6 * green + dark) / 255, (0, 0), 3), np.float32)
