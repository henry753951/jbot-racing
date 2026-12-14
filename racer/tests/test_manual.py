import pytest

from jbot_racer.drive.manual import DEADBAND, FALL_PER_S, RISE_PER_S, manual_duty


def held(left: float, right: float, steps: int, step_s: float = 0.05) -> tuple[float, float]:
    duty = (0.0, 0.0)
    for _ in range(steps):
        duty = manual_duty(left, right, duty, step_s)
    return duty


def test_a_held_small_stick_turns_both_wheels() -> None:
    # Forward with a touch of right: the slower wheel must not sit in the deadband.
    assert held(0.12, 0.08, 20) == pytest.approx((DEADBAND + 0.12, DEADBAND + 0.08))


def test_the_wheels_ramp_up_together_and_keep_their_ratio() -> None:
    left, right = manual_duty(1.0, 0.5, (0.0, 0.0), 0.05)
    assert left - DEADBAND == pytest.approx(RISE_PER_S * 0.05)
    assert (right - DEADBAND) / (left - DEADBAND) == pytest.approx(0.5)
    assert held(1.0, 0.5, 40) == pytest.approx((1.0, DEADBAND + 0.5))


def test_slowing_down_ramps_both_wheels_together() -> None:
    left, right = manual_duty(0.2, 0.1, (1.0, DEADBAND + 0.5), 0.05)
    step = FALL_PER_S * 0.05
    assert left - DEADBAND == pytest.approx(1.0 - DEADBAND - step)
    assert (1.0 - DEADBAND - (left - DEADBAND)) / (0.5 - (right - DEADBAND)) == pytest.approx(
        (1.0 - DEADBAND - 0.2) / 0.4
    )


def test_a_released_stick_slows_down_rather_than_stopping() -> None:
    left, right = manual_duty(0.0, 0.0, (0.5, 0.5), 0.05)
    assert left == right == pytest.approx(0.5 - FALL_PER_S * 0.05)


def test_a_long_pause_does_not_skip_the_ramp() -> None:
    left, _ = manual_duty(1.0, 1.0, (0.0, 0.0), 5.0)
    assert left == pytest.approx(DEADBAND + RISE_PER_S * 0.1)
