import numpy as np
import pytest

from jbot_track.trackmap import PIXELS_PER_SIDE, load_poster


def test_poster_loop_is_about_forty_marker_sides() -> None:
    assert load_poster().loop == pytest.approx(39.95, abs=0.05)


def test_drives_rightwards_from_the_start_line() -> None:
    track = load_poster()
    x, y, heading = track.to_map(np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]])).T
    assert x[1] - x[0] == pytest.approx(PIXELS_PER_SIDE, rel=0.05)
    assert abs(y[1] - y[0]) < 5
    assert abs(heading[0]) < np.radians(5)


def test_one_lap_turns_once_anticlockwise() -> None:
    track = load_poster()
    s = np.arange(0.0, track.loop, 0.05)
    assert np.sum(track.curvature(s)) * 0.05 == pytest.approx(-2 * np.pi, abs=0.1)


def test_offset_is_to_the_right_of_the_driving_direction() -> None:
    track = load_poster()
    centre, right = track.to_map(np.array([[0.0, 0.0, 0.0], [0.0, 0.3, 0.0]]))
    # Driving rightwards along the bottom of the picture, right is down: larger y.
    assert right[1] - centre[1] == pytest.approx(0.3 * PIXELS_PER_SIDE)
