import pytest

from jbot_track.control import (
    DEADBAND,
    Command,
    Gains,
    base_minus_law,
    command_for,
    compensate,
    kinematic_law,
)


def test_compensate_starts_commands_at_the_deadband() -> None:
    assert compensate(0.0) == 0.0
    assert compensate(0.004) == 0.0
    assert compensate(0.1) == pytest.approx(DEADBAND + 0.1)
    assert compensate(-0.1) == pytest.approx(-(DEADBAND + 0.1))
    assert compensate(2.0) == 1.0


@pytest.mark.parametrize("law", [0, 1])
def test_straight_drives_both_wheels_at_base(law: int) -> None:
    gains = Gains(law=law)
    command = command_for(gains, 0.0, None, 0.0)
    assert command.left == command.right == pytest.approx(compensate(gains.base))


@pytest.mark.parametrize("law", [0, 1])
def test_right_curvature_turns_the_left_wheel_faster(law: int) -> None:
    command = command_for(Gains(law=law), 1.0, None, 0.0)
    assert command.left > command.right


@pytest.mark.parametrize("law", [0, 1])
def test_slow_reduces_speed_with_curvature(law: int) -> None:
    gains = Gains(law=law, slow=0.07)
    speeds = [command_for(gains, k, None, 0.0).speed for k in (0.0, 1.0, -2.0, 3.0)]
    assert speeds[0] > speeds[1] > speeds[2] > speeds[3]


def test_base_minus_law_never_drives_backwards_overall() -> None:
    command = base_minus_law(Gains(base=0.1, slow=0.2), 3.0)
    assert command.speed == 0.0


def test_kinematic_law_limits_acceleration_but_not_braking() -> None:
    gains = Gains(base=0.2, slow=0.0, accel=0.4)
    rising = kinematic_law(gains, 0.0, Command(0.0, 0.0, speed=0.1), elapsed=0.1)
    assert rising.speed == pytest.approx(0.14)
    falling = kinematic_law(gains, 0.0, Command(0.0, 0.0, speed=0.5), elapsed=0.1)
    assert falling.speed == pytest.approx(0.2)


def test_unknown_law_is_refused() -> None:
    with pytest.raises(ValueError, match="law 2"):
        command_for(Gains(law=2), 0.0, None, 0.0)
