import math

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
    command = command_for(gains, 0.0, None, 1.0)
    assert command.left == command.right == pytest.approx(compensate(gains.base))


@pytest.mark.parametrize("law", [0, 1])
def test_right_curvature_turns_the_left_wheel_faster(law: int) -> None:
    command = command_for(Gains(law=law), 1.0, None, 1.0)
    assert command.left > command.right


@pytest.mark.parametrize("law", [0, 1])
def test_slow_reduces_speed_with_curvature(law: int) -> None:
    gains = Gains(law=law, slow=0.07)
    speeds = [command_for(gains, k, None, 1.0).speed for k in (0.0, 1.0, -2.0, 3.0)]
    assert speeds[0] > speeds[1] > speeds[2] > speeds[3]


def test_base_minus_law_never_drives_backwards_overall() -> None:
    command = base_minus_law(Gains(base=0.1, slow=0.2), 3.0)
    assert command.speed == 0.0


@pytest.mark.parametrize("curvature", [2.0, -2.0, 3.0])
def test_base_minus_law_stops_the_inner_wheel_rather_than_reversing_it(
    curvature: float,
) -> None:
    command = base_minus_law(Gains(), curvature)
    inner, outer = (command.right, command.left) if curvature > 0 else (command.left, command.right)
    assert inner == 0.0
    assert outer > 0.0


def test_boost_speeds_up_the_straight_only() -> None:
    plain = Gains(base=0.13, slow=0.045)
    boosted = Gains(base=0.13, slow=0.045, boost=0.2, straight=0.4)
    assert base_minus_law(boosted, 0.0).speed == pytest.approx(0.33)
    assert base_minus_law(plain, 0.2).speed < base_minus_law(boosted, 0.2).speed
    for curvature in (0.4, -0.4, 1.0, 2.0):
        assert base_minus_law(boosted, curvature) == base_minus_law(plain, curvature)


@pytest.mark.parametrize("curvature", [0.1, -0.2, 0.3])
def test_boost_drives_the_same_curve(curvature: float) -> None:
    def turn_ratio(command: Command) -> float:
        left, right = command.left - DEADBAND, command.right - DEADBAND
        return (left - right) / (left + right)

    plain = base_minus_law(Gains(), curvature)
    boosted = base_minus_law(Gains(boost=0.2), curvature)
    assert boosted.speed > plain.speed
    assert turn_ratio(boosted) == pytest.approx(turn_ratio(plain))


def test_wheels_ramp_up_from_rest() -> None:
    command = command_for(Gains(rise=1.5), 0.0, None, 0.02)
    assert command.left == command.right == pytest.approx(compensate(0.03))


def test_wheels_grow_at_most_rise_per_second() -> None:
    moving = Command(compensate(0.05), compensate(0.05), speed=0.05)
    command = command_for(Gains(rise=1.5), 0.0, moving, 0.02)
    assert command.left == command.right == pytest.approx(compensate(0.08))


def test_wheels_slow_at_once() -> None:
    gains = Gains()
    cruising = command_for(gains, 0.0, None, 1.0)
    command = command_for(gains, 1.0, cruising, 0.01)
    assert command == base_minus_law(gains, 1.0)


def test_a_wheel_that_turns_round_starts_from_rest() -> None:
    gains = Gains(law=1, base=0.2, slow=0.0, half_b=0.45, rise=1.5)
    cruising = Command(compensate(0.2), compensate(0.2), speed=0.2)
    command = command_for(gains, 3.0, cruising, 0.01)
    assert command.right == pytest.approx(compensate(-0.015))


def test_kinematic_law_starts_from_rest() -> None:
    command = kinematic_law(Gains(base=0.2, slow=0.0, accel=0.4), 0.0, None, elapsed=0.1)
    assert command.speed == pytest.approx(0.04)


def test_kinematic_law_limits_acceleration_but_not_braking() -> None:
    gains = Gains(base=0.2, slow=0.0, accel=0.4)
    rising = kinematic_law(gains, 0.0, Command(0.0, 0.0, speed=0.1), elapsed=0.1)
    assert rising.speed == pytest.approx(0.14)
    falling = kinematic_law(gains, 0.0, Command(0.0, 0.0, speed=0.5), elapsed=0.1)
    assert falling.speed == pytest.approx(0.2)


def test_unknown_law_is_refused() -> None:
    with pytest.raises(ValueError, match="law 2"):
        command_for(Gains(law=2), 0.0, None, 0.0)


def test_each_wheel_starts_from_its_own_deadband() -> None:
    gains = Gains(left_deadband=0.13, right_deadband=0.09)
    straight = base_minus_law(gains, 0.0)
    assert straight.left - straight.right == pytest.approx(0.04)


def test_the_forward_command_ramps_but_the_steering_does_not() -> None:
    gains = Gains(base=0.15, slow=0.05, steer=0.05, speed_rise=0.3, speed_fall=1.0, rise=math.inf)
    straight = base_minus_law(gains, 0.0)
    braking = command_for(gains, 2.0, straight, 0.02)
    assert braking.speed == pytest.approx(0.15 - 1.0 * 0.02)
    assert braking.left - braking.right == pytest.approx(
        base_minus_law(gains, 2.0, braking.speed).left
        - base_minus_law(gains, 2.0, braking.speed).right
    )
    slowed = base_minus_law(gains, 2.0)
    accelerating = command_for(gains, 0.0, slowed, 0.1)
    assert accelerating.speed == pytest.approx(slowed.speed + 0.3 * 0.1)
