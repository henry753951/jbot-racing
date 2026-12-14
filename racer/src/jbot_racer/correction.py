"""Undistortion and tint compensation of the JetBot camera, from its calibration files.

The files come from the owner's earlier calibration of this camera through jetbot 0.4.3's
`Camera` (sensor mode 3 at 816x616, scaled to 640x480): `camera-intrinsics.json` is an OpenCV
pinhole calibration on a checkerboard, `camera-tint.json` a radial model of the sensor's pink
cast fitted on the board's white cells. Both hold only for that capture and size.
"""

import asyncio
import json
from pathlib import Path
from typing import Any, Final

import cv2
import numpy as np
from cv2.typing import MatLike
from numpy.typing import NDArray

from jbot_racer.hardware import Camera
from jbot_racing_wire import Frame

INTRINSICS_FILE: Final = "camera-intrinsics.json"
TINT_FILE: Final = "camera-tint.json"

# Pixels this bright have clipped channels whose ratios say nothing about the cast; they fade
# out of the compensation between these levels, as in the profile's own preview.
_HIGHLIGHT_START: Final = 220.0
_HIGHLIGHT_SPAN: Final = 35.0


class CameraCorrection:
    """Maps a raw camera picture to an undistorted, colour-compensated one of the same size.

    The output is cropped so that every pixel is valid (OpenCV `alpha=0`); `camera_matrix` is
    the pinhole matrix of the output, in pixels, with no distortion left.
    """

    def __init__(self, intrinsics: dict[str, Any], tint: dict[str, Any]) -> None:
        width, height = intrinsics["image_size"]
        if tint["image_size"] != [width, height]:
            raise ValueError(
                f"tint profile is for {tint['image_size']}, intrinsics for {[width, height]}"
            )
        self.size: tuple[int, int] = (width, height)
        matrix = np.asarray(intrinsics["camera_matrix"], np.float64)
        distortion = np.asarray(intrinsics["distortion"], np.float64)
        self.camera_matrix: MatLike = cv2.getOptimalNewCameraMatrix(
            matrix, distortion, self.size, 0.0
        )[0]
        self._map_x, self._map_y = cv2.initUndistortRectifyMap(
            matrix, distortion, None, self.camera_matrix, self.size, cv2.CV_16SC2
        )
        self._excess_gain = self._remap(_excess_gain(tint, width, height))
        levels = np.arange(256, dtype=np.float32)
        self._highlight_lut = (
            255 * (1 - np.clip((levels - _HIGHLIGHT_START) / _HIGHLIGHT_SPAN, 0, 1))
        ).astype(np.uint8)

    def apply(self, image: MatLike) -> MatLike:
        """`image` is BGR at `size`; raises ValueError for any other size."""
        height, width = image.shape[:2]
        if (width, height) != self.size:
            raise ValueError(f"picture is {width}x{height}, the calibration {self.size}")
        undistorted = self._remap(image)
        blue, green, red = cv2.split(undistorted)
        unclipped = cv2.LUT(cv2.max(cv2.max(blue, green), red), self._highlight_lut)
        gain = cv2.multiply(
            self._excess_gain,
            cv2.merge([unclipped, unclipped, unclipped]),
            scale=1 / 255,
            dtype=cv2.CV_32F,
        )
        # Signed, because the cast is taken out of red and blue: their correction is negative.
        change = cv2.multiply(undistorted, gain, dtype=cv2.CV_16S)
        return cv2.add(undistorted, change, dtype=cv2.CV_8U)

    def _remap(self, image: MatLike) -> MatLike:
        return cv2.remap(image, self._map_x, self._map_y, cv2.INTER_LINEAR)


def _excess_gain(tint: dict[str, Any], width: int, height: int) -> NDArray[np.float32]:
    """Per pixel and BGR channel, the gain minus one that neutralises the cast.

    The profile models log(channel / green) for blue and red as offset + slope * r², r the
    distance from the picture's centre normalised per axis; gains keep the luminance of grey.
    """
    y, x = np.mgrid[:height, :width].astype(np.float32)
    radius_squared = np.minimum(
        ((x - width / 2) / (width / 2)) ** 2 + ((y - height / 2) / (height / 2)) ** 2,
        tint["radius_squared_limit"],
    )
    offset, slope = np.asarray(tint["coefficients"], np.float32)
    ratios = np.exp(offset + radius_squared[:, :, None] * slope)
    luminance = 0.114 * ratios[:, :, 0] + 0.587 + 0.299 * ratios[:, :, 1]
    gains = np.stack((luminance / ratios[:, :, 0], luminance, luminance / ratios[:, :, 1]), axis=2)
    low, high = tint["gain_limits"]
    return ((np.clip(gains, low, high) - 1) * tint["strength"]).astype(np.float32)


def load_correction(directory: Path) -> CameraCorrection:
    """Raises OSError if a file is missing, ValueError or KeyError if one is not a calibration."""
    intrinsics = json.loads((directory / INTRINSICS_FILE).read_text())
    tint = json.loads((directory / TINT_FILE).read_text())
    return CameraCorrection(intrinsics, tint)


class CorrectedCamera:
    """A `Camera` whose frames went through a `CameraCorrection`, keeping their `seq` and `t`.

    The work runs on a worker thread, one frame at a time: on the Nano a 640x480 frame takes
    about 23 ms to decode, correct and encode again.
    """

    def __init__(self, camera: Camera, correction: CameraCorrection, jpeg_quality: int) -> None:
        if (camera.width, camera.height) != correction.size:
            raise ValueError(
                f"camera is {camera.width}x{camera.height}, the calibration {correction.size}"
            )
        self._camera = camera
        self._correction = correction
        self._jpeg_quality = jpeg_quality

    @property
    def width(self) -> int:
        return self._camera.width

    @property
    def height(self) -> int:
        return self._camera.height

    @property
    def fps(self) -> int:
        return self._camera.fps

    async def read(self) -> Frame:
        frame = await self._camera.read()
        jpeg = await asyncio.to_thread(self._correct, frame.jpeg)
        return Frame(frame.seq, frame.t, jpeg)

    async def close(self) -> None:
        await self._camera.close()

    def _correct(self, jpeg: bytes) -> bytes:
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("camera frame is not a JPEG")
        ok, encoded = cv2.imencode(
            ".jpg", self._correction.apply(image), [cv2.IMWRITE_JPEG_QUALITY, self._jpeg_quality]
        )
        if not ok:
            raise ValueError("could not encode the corrected frame")
        return encoded.tobytes()
