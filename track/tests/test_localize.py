from collections.abc import Callable

import numpy as np
import pytest
from cv2.typing import MatLike

from jbot_racing_wire import DriveRecord
from jbot_track.localize import wheel_motion
from jbot_track.odometry import PictureOdometry
from jbot_track.wheels import H13


def test_straight_duty_moves_forward_without_turning() -> None:
    forward, turn = wheel_motion([DriveRecord(t=0.0, left=0.2, right=0.2)], 0.0, 1.0, H13)
    assert forward > 0
    assert turn == pytest.approx(0.0)


def test_duty_within_the_deadband_does_not_move() -> None:
    assert wheel_motion([DriveRecord(t=0.0, left=0.05, right=-0.05)], 0.0, 1.0, H13) == (0.0, 0.0)


def test_faster_left_wheel_turns_right() -> None:
    _, turn = wheel_motion([DriveRecord(t=0.0, left=0.3, right=0.15)], 0.0, 1.0, H13)
    assert turn > 0


def test_only_the_asked_interval_counts() -> None:
    drives = [DriveRecord(t=0.0, left=0.0, right=0.0), DriveRecord(t=1.0, left=0.2, right=0.2)]
    whole, _ = wheel_motion(drives, 0.0, 2.0, H13)
    second_half, _ = wheel_motion(drives, 1.5, 2.0, H13)
    assert second_half == pytest.approx(whole / 2)


def test_no_commands_yet_is_no_motion() -> None:
    assert wheel_motion([], 0.0, 1.0, H13) == (0.0, 0.0)


def test_picture_odometry_sees_the_ground_come_closer(
    frame: Callable[[str], MatLike],
) -> None:
    odometry = PictureOdometry()
    before = odometry.feature(frame("on_road"))
    # Ground 0.1 marker sides nearer: the view's rows run towards the robot.
    after = np.roll(before, 5, axis=0)
    seen = odometry.motion(before, after)
    assert seen is not None
    forward, turn = seen
    assert forward == pytest.approx(0.1, abs=0.02)
    assert turn == pytest.approx(0.0, abs=0.01)
