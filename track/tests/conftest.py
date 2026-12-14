from pathlib import Path

import cv2
import pytest
from cv2.typing import MatLike

from jbot_track import ground

# The frames in tests/frames were taken with the camera at the lab pose; the bird's-eye view
# reads these when it is first built, which is after this.
ground.PITCH_DEG = 35.0
ground.HEIGHT = 0.90

FRAMES = Path(__file__).parent / "frames"


def load_frame(name: str) -> MatLike:
    image = cv2.imread(str(FRAMES / f"{name}.jpg"))
    assert image is not None, name
    return image


@pytest.fixture
def frame():
    return load_frame
