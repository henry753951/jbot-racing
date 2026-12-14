import cv2
import numpy as np
import pytest

from jbot_track.ground import CAMERA_MATRIX, BirdsEye, ground_to_image, image_to_ground


def test_ground_straight_ahead_is_on_the_principal_column() -> None:
    u, _ = ground_to_image(0.0, 2.0)
    assert u == pytest.approx(CAMERA_MATRIX[0, 2])


def test_known_ground_point_lands_on_its_pixel() -> None:
    # pitch 35 degrees, height 0.9: the point sits 1.7449 ahead of the camera along its axis
    # and 0.1232 above it.
    u, v = ground_to_image(0.5, 1.5)
    assert u == pytest.approx(306.75 + 317.67 * 0.5 / 1.7449, abs=0.05)
    assert v == pytest.approx(231.21 - 318.83 * 0.1232 / 1.7449, abs=0.05)


def test_image_to_ground_inverts_ground_to_image() -> None:
    x = np.array([-1.0, 0.0, 0.3, 1.2])
    z = np.array([0.5, 1.0, 2.5, 3.0])
    pixels = ground_to_image(x, z)
    ground = image_to_ground(pixels[:, 0], pixels[:, 1])
    np.testing.assert_allclose(ground, np.stack([x, z], -1), atol=1e-9)


def test_pixels_above_the_horizon_have_no_ground() -> None:
    assert np.isnan(image_to_ground(320.0, 0.0)).all()


def test_birds_eye_puts_a_ground_point_where_its_coordinates_say() -> None:
    view = BirdsEye(x_range=(-2.0, 2.0), z_range=(0.3, 3.3), pixels_per_side=60)
    x, z = 0.7, 1.4
    camera_pixel = ground_to_image(x, z).reshape(1, 1, 2)
    seen = cv2.perspectiveTransform(camera_pixel, view.homography).reshape(2)
    np.testing.assert_allclose(seen, view.to_pixels(x, z), atol=0.01)
    assert view.size == (240, 180)
