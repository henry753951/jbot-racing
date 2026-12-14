"""From the voted curvature to wheel duty.

Duty is the racer's `Drive` unit, in [-1, 1]; curvature is 1 / marker side, positive right.
"""

import math
from dataclasses import dataclass
from typing import Final

DEADBAND: Final = 0.07
"""Duty below which a wheel of this JetBot does not turn on the poster, with the old tyres;
a wheel calibration (`wheels`) measures each wheel's own and sets `Gains.left_deadband` and
`Gains.right_deadband`."""


@dataclass(frozen=True)
class Gains:
    """Everything the pilot can be tuned by. The defaults are the best set measured on the
    poster: no losses over 30 s."""

    base: float = 0.18
    """Forward command on a straight, above the deadband."""
    steer: float = 0.049
    """Law 0: wheel difference per unit curvature."""
    look: float = 1.6
    """Length of the voted arcs, marker sides."""
    slow: float = 0.07
    """Law 0: forward command taken off per unit |curvature|. Law 1: speed divided by
    1 + slow * |curvature|."""
    smooth: float = 0.05
    """Vote penalty per unit curvature away from the last one."""
    alpha: float = 0.6
    """Low-pass weight of the newest curvature, in (0, 1]."""
    unknown: float = 0.06
    """Clearance credited to ground the camera cannot see, marker sides."""
    reach: float = 0.35
    """How far from a dash an arc still earns dash support, marker sides; wider cuts corners."""
    hug: float = 0.0
    """How far inside the road's middle the robot drives a bend of |curvature| 1 or tighter,
    marker sides; in proportion in a gentler one. The road's edge is 0.5 from its middle."""
    lead: float = 0.0
    """Pace notes: seconds of driving the steering runs ahead of the camera, which shows a
    bend only after the robot is in it."""
    turn_in: float = 0.0
    """Curvature added to the camera's, 1 / marker side; pace notes set it from `lead`."""
    pivot: float = 0.0
    """Law 0: the least command of the outer wheel while the inner one stands, so a pivot does
    not crawl."""
    half_b: float = 0.45
    """Law 1: half the wheel track, marker sides."""
    accel: float = 0.4
    """Law 1: how fast the speed may rise, command per second; it falls at once."""
    rise: float = 1.5
    """How fast either wheel's command may grow, command per second, so a wheel that speeds
    up does not spin on the poster; it may shrink at once. Unmeasured on the robot; `inf`
    lifts the limit."""
    boost: float = 0.0
    """Law 0: forward command added on a straight, fading out linearly by |curvature| =
    `straight`. Unmeasured on the robot. The racer's `max_duty` must leave room for
    `base + boost + DEADBAND`, or it scales both wheels down."""
    straight: float = 0.4
    """Law 0: |curvature| from which `boost` is gone, 1 / marker side; positive."""
    law: int = 0
    """0: base minus slow; 1: kinematic. See `steer`."""
    speed_rise: float = math.inf
    """Law 0: how fast the forward command may grow, per second. The wheel difference keeps
    its ratio to it, so the robot drives the curve it was steered to at whatever speed."""
    speed_fall: float = math.inf
    """Law 0: how fast the forward command may shrink, per second. Steering is never
    limited by either."""
    left_deadband: float = DEADBAND
    """Duty at which the left wheel starts to move the robot; its commands are measured from
    it. Measured on the tape tyres, the wheels differ by up to 0.04, half a slow command."""
    right_deadband: float = DEADBAND


@dataclass(frozen=True)
class Command:
    """Wheel duty to send, and the forward command it was made from."""

    left: float
    right: float
    speed: float


def compensate(command: float, deadband: float = DEADBAND) -> float:
    """Wheel duty for a command measured from the deadband: a non-zero command starts where
    the wheel starts to turn. Commands under 0.005 stop the wheel; the result is in [-1, 1]."""
    if abs(command) < 0.005:
        return 0.0
    magnitude = min(deadband + abs(command), 1.0)
    return magnitude if command > 0 else -magnitude


def base_minus_law(gains: Gains, curvature: float, speed: float | None = None) -> Command:
    """Law 0, the one that works: forward `base - slow * |k|`, never negative, plus `boost`
    on a straight, and the wheels `steer * k` apart. The boost widens that difference in
    proportion, so the robot drives the same curve faster, not a straighter one; so does a
    `speed` given instead of the law's own, which `command_for` ramps. The inner
    wheel stops rather than turns backwards, so the tightest turn pivots on it: past zero,
    `compensate` would flip it from +DEADBAND to -DEADBAND."""
    cornering = max(0.0, gains.base - gains.slow * abs(curvature))
    straightness = max(0.0, 1.0 - abs(curvature) / gains.straight)
    if speed is None:
        speed = cornering + gains.boost * straightness
    difference = gains.steer * curvature * (speed / cornering if cornering > 0 else 1.0)
    left, right = max(0.0, speed + difference), max(0.0, speed - difference)
    if min(left, right) == 0.0 and curvature != 0.0:
        left, right = (
            (max(left, gains.pivot), 0.0) if curvature > 0 else (0.0, max(right, gains.pivot))
        )
    return Command(
        compensate(left, gains.left_deadband),
        compensate(right, gains.right_deadband),
        speed,
    )


def kinematic_law(
    gains: Gains, curvature: float, previous: Command | None, elapsed: float
) -> Command:
    """Law 1: speed `base / (1 + slow * |k|)`, rising at most `accel` per second from
    `previous` (`elapsed` seconds ago; None is at rest), and wheels `v * (1 +- half_b * k)`
    as for a differential drive. Measured on the poster it is worse than law 0: at base 0.18
    over 30 s it lost the road 19 times (0.12: 9 times), law 0 none. It stays for
    comparison."""
    target = gains.base / (1 + gains.slow * abs(curvature))
    previous_speed = 0.0 if previous is None else previous.speed
    if target <= previous_speed:
        speed = target
    else:
        speed = min(target, previous_speed + gains.accel * elapsed)
    return Command(
        compensate(speed * (1 + gains.half_b * curvature), gains.left_deadband),
        compensate(speed * (1 - gains.half_b * curvature), gains.right_deadband),
        speed,
    )


def command_for(
    gains: Gains, curvature: float, previous: Command | None, elapsed: float
) -> Command:
    """The command of `gains.law` for `curvature`, each wheel's command grown at most
    `gains.rise` per second from `previous`, sent `elapsed` seconds ago. None is at rest: the
    first command after a start or a stop ramps up from the deadband."""
    if gains.law == 0:
        wanted = base_minus_law(gains, curvature)
        if previous is not None:
            ramped = _ramped(
                wanted.speed, previous.speed, gains.speed_rise, gains.speed_fall, elapsed
            )
            if ramped != wanted.speed:
                wanted = base_minus_law(gains, curvature, ramped)
    elif gains.law == 1:
        wanted = kinematic_law(gains, curvature, previous, elapsed)
    else:
        raise ValueError(f"no control law {gains.law}; 0 or 1")
    # An infinite rise times no time at all is NaN, which no wheel can be sent.
    most = gains.rise * elapsed if elapsed > 0 else 0.0
    left_previous = 0.0 if previous is None else previous.left
    right_previous = 0.0 if previous is None else previous.right
    left = _rise_limited(wanted.left, left_previous, most, gains.left_deadband)
    right = _rise_limited(wanted.right, right_previous, most, gains.right_deadband)
    return Command(left, right, wanted.speed)


def _ramped(wanted: float, previous: float, rise: float, fall: float, elapsed: float) -> float:
    if wanted > previous:
        return wanted if math.isinf(rise) else min(wanted, previous + rise * elapsed)
    return wanted if math.isinf(fall) else max(wanted, previous - fall * elapsed)


def _rise_limited(wanted: float, previous: float, most: float, deadband: float) -> float:
    """Duty `wanted`, its command at most `most` larger than that of duty `previous`; a wheel
    that turns round grows from rest."""
    start = _command_of(previous, deadband) if previous * wanted > 0 else 0.0
    command = _command_of(wanted, deadband)
    if abs(command) <= abs(start) + most:
        return wanted
    return compensate(math.copysign(abs(start) + most, command), deadband)


def _command_of(duty: float, deadband: float) -> float:
    """The command `compensate` made `duty` from."""
    if duty == 0.0:
        return 0.0
    return math.copysign(abs(duty) - deadband, duty)
