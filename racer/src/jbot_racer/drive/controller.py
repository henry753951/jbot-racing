import asyncio
import logging
import math
from collections.abc import Callable
from typing import Final

from jbot_racer.drive.manual import RISE_PER_S, RISE_RANGE, manual_duty
from jbot_racer.hardware import Motors

log = logging.getLogger(__name__)

DEFAULT_MAX_DUTY: Final = 0.3
DEFAULT_COMMAND_TIMEOUT_S: Final = 0.3

COAST_STEP_S: Final = 0.02
"""How often the racer slows the wheels itself after a person lets go of the stick: the
phone sends one stop and nothing after it."""

# How soon a stop that failed (an I2C error) is tried again; until one gets through the motors
# may still run at their last duty.
_STOP_RETRY_S: Final = 0.05


class EstopEngagedError(Exception):
    """The e-stop is engaged; nothing may move the motors until it is released."""


class DriveController:
    """Applies wheel duty to the motors within the safety rules and reports each change.

    Both wheels are scaled by the same factor so neither exceeds `max_duty`, which keeps the
    ratio between them and so the curve the robot drives. The motors stop when no `drive`
    arrives within `command_timeout_s`, and when the e-stop engages; while it is engaged
    `drive` is refused. A stop the motors refuse is retried until one gets through. Needs a
    running event loop. `on_change(left, right)` gets every change of the applied duty and must
    not block.
    """

    def __init__(
        self,
        motors: Motors,
        on_change: Callable[[float, float], None],
        *,
        max_duty: float = DEFAULT_MAX_DUTY,
        command_timeout_s: float = DEFAULT_COMMAND_TIMEOUT_S,
    ) -> None:
        if not command_timeout_s > 0:
            raise ValueError(f"command timeout must be positive, not {command_timeout_s}")
        self._motors = motors
        self._on_change = on_change
        self._max_duty = _valid_max_duty(max_duty)
        self._command_timeout_s = command_timeout_s
        self._applied = (0.0, 0.0)
        self._estopped = False
        self._watchdog: asyncio.TimerHandle | None = None
        # The last manual duty before max_duty scaled it, and when it was asked for: the rise
        # limit grows from it, so scaling does not change the ratio between the wheels.
        self._manual: tuple[float, float, float] | None = None
        self._manual_rise = RISE_PER_S
        self._coast: asyncio.TimerHandle | None = None

    @property
    def applied(self) -> tuple[float, float]:
        """The duty the motors have now, left and right."""
        return self._applied

    @property
    def max_duty(self) -> float:
        return self._max_duty

    @property
    def command_timeout_s(self) -> float:
        return self._command_timeout_s

    @property
    def estopped(self) -> bool:
        return self._estopped

    def set_max_duty(self, max_duty: float) -> None:
        """Raises ValueError outside (0, 1]. A lower limit applies to the wheels at once."""
        self._max_duty = _valid_max_duty(max_duty)
        if max(map(abs, self._applied)) > self._max_duty:
            self._set(*_limit(*self._applied, self._max_duty))

    @property
    def manual_rise(self) -> float:
        return self._manual_rise

    def set_manual_rise(self, per_s: float) -> None:
        """How fast the wheels may speed up under `drive_manual`, duty per second. Raises
        ValueError outside `RISE_RANGE`."""
        low, high = RISE_RANGE
        if not low <= per_s <= high:
            raise ValueError(f"wheel ramp must be in [{low:g}, {high:g}] per second, not {per_s}")
        self._manual_rise = per_s

    def drive(self, left: float, right: float) -> None:
        """Apply wheel duty until the next call or the command timeout. Raises
        EstopEngagedError while the e-stop is engaged, ValueError for a non-finite duty, and
        the motors' OSError after stopping them."""
        if self._estopped:
            raise EstopEngagedError("the e-stop is engaged")
        if not (math.isfinite(left) and math.isfinite(right)):
            raise ValueError(f"duty must be finite, not ({left}, {right})")
        self._stop_coasting()
        self._set(*_limit(left, right, self._max_duty))
        if self._applied == (0.0, 0.0):
            self._disarm_watchdog()
        else:
            self._arm_watchdog()

    def drive_manual(self, left: float, right: float) -> None:
        """Apply a person's stick through the wheel calibration (`manual.manual_duty`), then
        as `drive`, with the same errors. A released stick (0, 0) slows the wheels together
        to a stop over a fraction of a second, every `COAST_STEP_S`, with no further command;
        `stop`, the e-stop, the command timeout and any other command end the coast."""
        if not (math.isfinite(left) and math.isfinite(right)):
            raise ValueError(f"stick must be finite, not ({left}, {right})")
        loop = asyncio.get_running_loop()
        now = loop.time()
        # From rest the first command gets the longest step manual_duty credits; nothing would
        # ever move if it were credited no time at all.
        previous_left, previous_right, elapsed = 0.0, 0.0, math.inf
        if self._manual is not None and self._applied != (0.0, 0.0):
            previous_left, previous_right, since = self._manual
            elapsed = now - since
        duty = manual_duty(left, right, (previous_left, previous_right), elapsed, self._manual_rise)
        self.drive(*duty)
        self._manual = (*duty, now)
        if (left, right) == (0.0, 0.0) and self._applied != (0.0, 0.0):
            self._coast = loop.call_later(COAST_STEP_S, self._coast_step)

    def _coast_step(self) -> None:
        self._coast = None
        try:
            self.drive_manual(0.0, 0.0)
        except (OSError, EstopEngagedError):
            log.exception("coasting to a stop failed; the motors are stopped")

    def _stop_coasting(self) -> None:
        if self._coast is not None:
            self._coast.cancel()
            self._coast = None

    def stop(self) -> None:
        self._halt()

    def engage_estop(self) -> None:
        self._estopped = True
        self._halt()

    def release_estop(self) -> None:
        self._estopped = False

    def close(self) -> None:
        """Stop the motors for good: no retry is left scheduled."""
        self._disarm_watchdog()
        self._stop_coasting()
        self._motors.stop()
        self._report(0.0, 0.0)

    def _set(self, left: float, right: float) -> None:
        try:
            self._motors.set_duty(left, right)
        except BaseException:
            self._halt()
            raise
        self._report(left, right)

    def _report(self, left: float, right: float) -> None:
        if (left, right) != self._applied:
            self._applied = (left, right)
            self._on_change(left, right)

    def _disarm_watchdog(self) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
            self._watchdog = None

    def _arm_watchdog(self) -> None:
        self._disarm_watchdog()
        loop = asyncio.get_running_loop()
        self._watchdog = loop.call_later(self._command_timeout_s, self._halt_on_timer)

    def _halt_on_timer(self) -> None:
        self._watchdog = None
        try:
            self._halt()
        except OSError:
            log.exception("stopping the motors failed; trying again")

    def _halt(self) -> None:
        self._disarm_watchdog()
        self._stop_coasting()
        try:
            self._motors.stop()
        except BaseException:
            self._watchdog = asyncio.get_running_loop().call_later(
                _STOP_RETRY_S, self._halt_on_timer
            )
            raise
        self._report(0.0, 0.0)


def _valid_max_duty(max_duty: float) -> float:
    if not 0 < max_duty <= 1:
        raise ValueError(f"max duty must be in (0, 1], not {max_duty}")
    return max_duty


def _limit(left: float, right: float, max_duty: float) -> tuple[float, float]:
    peak = max(abs(left), abs(right))
    if peak <= max_duty:
        return left, right
    scale = max_duty / peak
    # min() absorbs rounding: max_duty / peak * peak can come out a hair above max_duty.
    return (
        math.copysign(min(abs(left) * scale, max_duty), left),
        math.copysign(min(abs(right) * scale, max_duty), right),
    )
