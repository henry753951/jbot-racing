from pathlib import Path

import cv2
import numpy as np
import pytest

from jbot_racer.correction import CameraCorrection, CorrectedCamera, load_correction
from jbot_racing_wire import Frame

CALIBRATION = Path(__file__).parents[2] / "calibration"


@pytest.fixture(scope="module")
def correction() -> CameraCorrection:
    return load_correction(CALIBRATION)


def _intrinsics() -> tuple[np.ndarray, np.ndarray]:
    import json

    data = json.loads((CALIBRATION / "camera-intrinsics.json").read_text())
    return np.asarray(data["camera_matrix"]), np.asarray(data["distortion"])


def test_a_point_lands_where_a_distortion_free_camera_would_see_it(
    correction: CameraCorrection,
) -> None:
    matrix, distortion = _intrinsics()
    # A point well off the optical axis, where this wide lens bends most.
    point = np.array([[[0.6, 0.45, 1.0]]])
    zero = np.zeros(3)
    seen, _ = cv2.projectPoints(point, zero, zero, matrix, distortion)
    ideal, _ = cv2.projectPoints(point, zero, zero, correction.camera_matrix, None)
    raw = np.zeros((480, 640, 3), np.uint8)
    cv2.circle(raw, tuple(np.round(seen[0, 0]).astype(int)), 3, (255, 255, 255), -1)

    corrected = correction.apply(raw)

    ys, xs = np.nonzero(corrected[:, :, 1] > 128)
    centre = np.array([xs.mean(), ys.mean()])
    assert np.linalg.norm(centre - ideal[0, 0]) < 1.5
    assert np.linalg.norm(seen[0, 0] - ideal[0, 0]) > 10


def test_the_pink_cast_toward_the_edges_is_taken_out(correction: CameraCorrection) -> None:
    pink_grey = np.full((480, 640, 3), (150, 120, 160), np.uint8)

    corrected = correction.apply(pink_grey)

    for corner in ((30, 30), (450, 610)):
        blue, _, red = corrected[corner].astype(int)
        assert blue < 145
        assert red < 145


def test_clipped_white_stays_white(correction: CameraCorrection) -> None:
    white = np.full((480, 640, 3), 255, np.uint8)

    assert (correction.apply(white)[100:380, 100:540] == 255).all()


def test_rejects_a_picture_of_another_size(correction: CameraCorrection) -> None:
    with pytest.raises(ValueError, match="640x360"):
        correction.apply(np.zeros((360, 640, 3), np.uint8))


class _OneFrameCamera:
    width = 640
    height = 480
    fps = 30

    def __init__(self, jpeg: bytes) -> None:
        self.jpeg = jpeg
        self.closed = False

    async def read(self) -> Frame:
        return Frame(7, 12.5, self.jpeg)

    async def close(self) -> None:
        self.closed = True


async def test_corrected_camera_keeps_seq_and_time(correction: CameraCorrection) -> None:
    ok, jpeg = cv2.imencode(".jpg", np.full((480, 640, 3), 128, np.uint8))
    assert ok
    inner = _OneFrameCamera(jpeg.tobytes())
    camera = CorrectedCamera(inner, correction, jpeg_quality=80)

    frame = await camera.read()
    await camera.close()

    assert (frame.seq, frame.t) == (7, 12.5)
    picture = cv2.imdecode(np.frombuffer(frame.jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert picture is not None
    assert picture.shape == (480, 640, 3)
    assert inner.closed


def test_corrected_camera_refuses_a_camera_of_another_size(
    correction: CameraCorrection,
) -> None:
    inner = _OneFrameCamera(b"")
    inner.height = 360

    with pytest.raises(ValueError, match="640x360"):
        CorrectedCamera(inner, correction, jpeg_quality=80)
