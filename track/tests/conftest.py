from pathlib import Path

import cv2
import pytest
from cv2.typing import MatLike

FRAMES = Path(__file__).parent / "frames"


def load_frame(name: str) -> MatLike:
    image = cv2.imread(str(FRAMES / f"{name}.jpg"))
    assert image is not None, name
    return image


@pytest.fixture
def frame():
    return load_frame
