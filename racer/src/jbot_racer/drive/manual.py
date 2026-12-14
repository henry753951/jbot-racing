"""Wheel duty for a person's stick, calibrated for this JetBot's motors.

The same wheel model as `track`'s pilot (`jbot_track.control`), which applies it itself and
sends raw `Drive`; only `ManualDrive` from the phone and the dashboard goes through here.
"""

import math
from typing import Final

DEADBAND: Final = 0.07
"""Duty below which a wheel of the course JetBot does not turn on the poster."""

RISE_PER_S: Final = 1.5
"""How fast the wheels' command may grow by default, so a wheel that speeds up does not spin."""
FALL_PER_S: Final = 4.0
"""How fast it may shrink: quicker than it grows, still slow enough that the wheels slow down
together instead of one stopping before the other."""
RISE_RANGE: Final = (0.2, 20.0)
"""The rise limits a person may set, per second; 20 is as good as none."""

_LONGEST_STEP_S: Final = 0.1
"""Longest gap between two commands the limits credit, so the first command after a pause
still ramps from what the motors have."""


def manual_duty(
    left: float,
    right: float,
    previous: tuple[float, float],
    elapsed_s: float,
    rise_per_s: float = RISE_PER_S,
) -> tuple[float, float]:
    """Duty for a stick's wheel commands `left`, `right` in [-1, 1], from `previous`, the duty
    the wheels have now, `elapsed_s` seconds (capped at 0.1 s) after it was set.

    A non-zero command starts where the wheel starts to turn, so a small stick input never
    leaves one wheel stalled while the other drives. Both wheels move toward the stick along
    one straight line in command space, by at most `rise_per_s` per second while the faster
    wheel speeds up and `FALL_PER_S` while it slows down: they arrive together, so the robot
    holds its line while it speeds up, slows down or turns harder. A released stick (both
    commands 0) stops at once, since nothing may follow it. The result is in [-1, 1];
    `max_duty` still applies after it."""
    wanted = (max(-1.0, min(left, 1.0)), max(-1.0, min(right, 1.0)))
    if wanted == (0.0, 0.0):
        return 0.0, 0.0
    start = (_command_of(previous[0]), _command_of(previous[1]))
    speeding_up = max(map(abs, wanted)) > max(map(abs, start))
    step_s = max(0.0, min(elapsed_s, _LONGEST_STEP_S))
    most = (rise_per_s if speeding_up else FALL_PER_S) * step_s
    change = (wanted[0] - start[0], wanted[1] - start[1])
    largest = max(map(abs, change))
    if largest > most:
        share = most / largest
        wanted = (start[0] + change[0] * share, start[1] + change[1] * share)
    return _compensate(wanted[0]), _compensate(wanted[1])


def _compensate(command: float) -> float:
    if abs(command) < 0.005:
        return 0.0
    return math.copysign(min(DEADBAND + abs(command), 1.0), command)


def _command_of(duty: float) -> float:
    return math.copysign(max(0.0, abs(duty) - DEADBAND), duty)
