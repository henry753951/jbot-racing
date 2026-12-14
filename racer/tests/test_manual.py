import pytest

from jbot_racer.drive.manual import DEADBAND, RISE_PER_S, manual_duty


def held(command: float, steps: int, step_s: float = 0.05) -> float:
    duty = 0.0
    for _ in range(steps):
        duty = manual_duty(command, duty, step_s)
    return duty


def test_a_held_small_stick_turns_both_wheels() -> None:
    # Forward with a touch of right: the slower wheel must not sit in the deadband.
    left, right = held(0.12, 20), held(0.08, 20)
    assert left == pytest.approx(DEADBAND + 0.12)
    assert right == pytest.approx(DEADBAND + 0.08)


def test_the_stick_ramps_up_from_rest_and_lets_go_at_once() -> None:
    first = manual_duty(1.0, 0.0, 0.05)
    assert first == pytest.approx(DEADBAND + RISE_PER_S * 0.05)
    assert held(1.0, 20) == 1.0
    assert manual_duty(0.0, 1.0, 0.05) == 0.0
    assert manual_duty(0.2, 1.0, 0.05) == pytest.approx(DEADBAND + 0.2)


def test_a_wheel_that_reverses_grows_from_rest() -> None:
    assert manual_duty(-1.0, 0.8, 0.05) == pytest.approx(-(DEADBAND + RISE_PER_S * 0.05))


def test_a_long_pause_does_not_skip_the_ramp() -> None:
    assert manual_duty(1.0, 0.0, 5.0) == pytest.approx(DEADBAND + RISE_PER_S * 0.1)
