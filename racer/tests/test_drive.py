import asyncio

import pytest

from jbot_racer.drive import DriveController, EstopEngagedError
from jbot_racer.hardware import SimulatedMotors

from .conftest import RunVirtual, StubbornMotors

TIMEOUT_S = 0.3


def controlled(
    motors: SimulatedMotors | None = None,
) -> tuple[DriveController, SimulatedMotors, list[tuple[float, float]]]:
    motors = motors or SimulatedMotors()
    changes: list[tuple[float, float]] = []
    drive = DriveController(
        motors,
        lambda left, right: changes.append((left, right)),
        max_duty=0.5,
        command_timeout_s=TIMEOUT_S,
    )
    return drive, motors, changes


async def test_duty_is_scaled_into_max_duty_keeping_the_ratio_between_wheels() -> None:
    drive, motors, changes = controlled()

    drive.drive(0.2, -0.1)
    assert (motors.left, motors.right) == pytest.approx((0.2, -0.1))

    drive.drive(1.0, -0.5)
    assert (motors.left, motors.right) == pytest.approx((0.5, -0.25))

    drive.drive(3.0, 3.0)
    assert (motors.left, motors.right) == (0.5, 0.5)
    assert changes == [(0.2, -0.1), (0.5, -0.25), (0.5, 0.5)]


async def test_a_lower_max_duty_applies_at_once_and_bad_limits_are_refused() -> None:
    drive, motors, _ = controlled()
    drive.drive(0.5, 0.25)

    drive.set_max_duty(0.2)
    assert (motors.left, motors.right) == pytest.approx((0.2, 0.1))

    for bad in (0.0, -0.1, 1.5, float("nan")):
        with pytest.raises(ValueError, match="max duty"):
            drive.set_max_duty(bad)
    assert drive.max_duty == 0.2


async def test_only_changes_of_applied_duty_are_reported() -> None:
    drive, _, changes = controlled()

    drive.drive(0.3, 0.3)
    drive.drive(0.3, 0.3)
    drive.drive(0.9, 0.9)
    drive.drive(0.8, 0.8)

    assert changes == [(0.3, 0.3), (0.5, 0.5)]


def test_motors_stop_when_commands_stop_arriving(run_virtual: RunVirtual) -> None:
    async def main() -> None:
        drive, motors, changes = controlled()

        drive.drive(0.3, 0.3)
        await asyncio.sleep(0.2)
        drive.drive(0.4, 0.4)
        await asyncio.sleep(0.2)
        assert (motors.left, motors.right) == (0.4, 0.4)

        await asyncio.sleep(0.15)
        assert (motors.left, motors.right) == (0.0, 0.0)
        assert changes[-1] == (0.0, 0.0)

    run_virtual(main())


def test_the_estop_stops_the_motors_and_latches_until_released(run_virtual: RunVirtual) -> None:
    async def main() -> None:
        drive, motors, _ = controlled()
        drive.drive(0.3, 0.3)

        drive.engage_estop()
        assert (motors.left, motors.right) == (0.0, 0.0)
        assert drive.estopped
        with pytest.raises(EstopEngagedError):
            drive.drive(0.3, 0.3)
        await asyncio.sleep(1.0)
        assert (motors.left, motors.right) == (0.0, 0.0)

        drive.release_estop()
        drive.drive(0.3, 0.3)
        assert (motors.left, motors.right) == (0.3, 0.3)

    run_virtual(main())


def test_a_stop_the_motors_refuse_is_retried_until_it_gets_through(
    run_virtual: RunVirtual,
) -> None:
    async def main() -> None:
        motors = StubbornMotors(refusals=3)
        drive, _, changes = controlled(motors)

        drive.drive(0.3, 0.3)
        await asyncio.sleep(TIMEOUT_S + 0.01)
        assert (motors.left, motors.right) == (0.3, 0.3)

        await asyncio.sleep(0.5)
        assert (motors.left, motors.right) == (0.0, 0.0)
        assert changes == [(0.3, 0.3), (0.0, 0.0)]

    run_virtual(main())


def test_an_estop_the_motors_refuse_still_latches_and_keeps_stopping(
    run_virtual: RunVirtual,
) -> None:
    async def main() -> None:
        motors = StubbornMotors(refusals=0)
        drive, _, _ = controlled(motors)
        drive.drive(0.3, 0.3)
        motors.refusals = 2

        with pytest.raises(OSError, match="Remote I/O"):
            drive.engage_estop()
        with pytest.raises(EstopEngagedError):
            drive.drive(0.4, 0.4)

        await asyncio.sleep(0.5)
        assert (motors.left, motors.right) == (0.0, 0.0)

    run_virtual(main())


class FailingMotors(SimulatedMotors):
    def set_duty(self, left: float, right: float) -> None:
        super().set_duty(left, right)
        raise OSError(121, "Remote I/O error")


async def test_motors_stop_before_a_motor_error_propagates() -> None:
    drive, motors, _ = controlled(FailingMotors())

    with pytest.raises(OSError, match="Remote I/O"):
        drive.drive(0.3, 0.3)

    assert (motors.left, motors.right) == (0.0, 0.0)
    assert drive.applied == (0.0, 0.0)


def test_a_released_stick_coasts_to_a_stop_with_no_more_commands(
    run_virtual: RunVirtual,
) -> None:
    async def main() -> None:
        drive, motors, changes = controlled()
        for _ in range(20):
            drive.drive_manual(0.4, 0.4)
            await asyncio.sleep(0.05)
        cruising = motors.left
        drive.drive_manual(0.0, 0.0)
        assert 0 < motors.left < cruising
        await asyncio.sleep(0.25)
        assert (motors.left, motors.right) == (0.0, 0.0)
        slowing = [left for left, _ in changes[changes.index((cruising, cruising)) :]]
        assert slowing == sorted(slowing, reverse=True)
        assert len(slowing) > 3

    run_virtual(main())


def test_the_estop_ends_a_coast_at_once(run_virtual: RunVirtual) -> None:
    async def main() -> None:
        drive, motors, _ = controlled()
        for _ in range(20):
            drive.drive_manual(0.4, 0.4)
            await asyncio.sleep(0.05)
        drive.drive_manual(0.0, 0.0)
        drive.engage_estop()
        assert (motors.left, motors.right) == (0.0, 0.0)
        await asyncio.sleep(0.5)
        assert (motors.left, motors.right) == (0.0, 0.0)

    run_virtual(main())
