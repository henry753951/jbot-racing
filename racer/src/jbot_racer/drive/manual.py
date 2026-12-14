"""Wheel duty for a person's stick, calibrated for this JetBot's motors.

The same wheel model as `track`'s pilot (`jbot_track.control`), which applies it itself and
sends raw `Drive`; only `ManualDrive` from the phone and the dashboard goes through here.
"""

import math
from typing import Final

DEADBAND: Final = 0.07
"""Duty below which a wheel of the course JetBot does not turn on the poster."""

RISE_PER_S: Final = 1.5
"""How fast a wheel's command may grow by default, so a wheel that speeds up does not spin;
it may shrink at once."""
RISE_RANGE: Final = (0.2, 20.0)
"""The rise limits a person may set, per second; 20 is as good as none."""

_LONGEST_STEP_S: Final = 0.1
"""Longest gap between two commands the rise limit credits, so the first command after a
pause still ramps up from what the motors have."""


def manual_duty(
    command: float, previous_duty: float, elapsed_s: float, rise_per_s: float = RISE_PER_S
) -> float:
    """Duty for one wheel's stick `command` in [-1, 1]: a non-zero command starts where the
    wheel starts to turn, so a small stick input never leaves one wheel stalled while the other
    drives, and it grows at most `rise_per_s` from `previous_duty`, the duty the wheel has now,
    over `elapsed_s` seconds (capped at 0.1 s). A wheel that changes direction grows from rest.
    The result is in [-1, 1]; `max_duty` still applies after it."""
    command = max(-1.0, min(command, 1.0))
    start = _command_of(previous_duty) if previous_duty * command > 0 else 0.0
    most = rise_per_s * max(0.0, min(elapsed_s, _LONGEST_STEP_S))
    if abs(command) > abs(start) + most:
        command = math.copysign(abs(start) + most, command)
    return _compensate(command)


def _compensate(command: float) -> float:
    if abs(command) < 0.005:
        return 0.0
    return math.copysign(min(DEADBAND + abs(command), 1.0), command)


def _command_of(duty: float) -> float:
    return math.copysign(max(0.0, abs(duty) - DEADBAND), duty)
