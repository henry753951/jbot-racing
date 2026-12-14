import pytest

from jbot_racing_wire import DriveRecord
from jbot_track.localize import wheel_motion


def test_straight_duty_moves_forward_without_turning() -> None:
    forward, turn = wheel_motion([DriveRecord(t=0.0, left=0.2, right=0.2)], 0.0, 1.0)
    assert forward > 0
    assert turn == pytest.approx(0.0)


def test_duty_within_the_deadband_does_not_move() -> None:
    assert wheel_motion([DriveRecord(t=0.0, left=0.05, right=-0.05)], 0.0, 1.0) == (0.0, 0.0)


def test_faster_left_wheel_turns_right() -> None:
    _, turn = wheel_motion([DriveRecord(t=0.0, left=0.3, right=0.15)], 0.0, 1.0)
    assert turn > 0


def test_only_the_asked_interval_counts() -> None:
    drives = [DriveRecord(t=0.0, left=0.0, right=0.0), DriveRecord(t=1.0, left=0.2, right=0.2)]
    whole, _ = wheel_motion(drives, 0.0, 2.0)
    second_half, _ = wheel_motion(drives, 1.5, 2.0)
    assert second_half == pytest.approx(whole / 2)


def test_no_commands_yet_is_no_motion() -> None:
    assert wheel_motion([], 0.0, 1.0) == (0.0, 0.0)
