"""The wheels' response to duty on this robot and these tyres, and how to measure it.

A calibration drives short test moves on the spot and watches the printed ground move with
`PictureOdometry`, so the robot must stand on print (near the start line is best) with about
30 cm free around it. It finds where each wheel starts to move the robot, then how fast the
robot goes forward and turns per unit of duty above that.
"""

import asyncio
import json
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final, Protocol

import cv2
import numpy as np
from numpy.typing import NDArray

from jbot_racing_wire import ClientMessage, Drive, Frame
from jbot_track.odometry import PictureOdometry


@dataclass(frozen=True)
class WheelModel:
    """Units as `WheelCalibration` on the wire: deadbands in duty; `forward` marker sides per
    second per unit of mean duty above the deadband; `turn` radians per second per unit of
    wheel difference (left minus right) above the deadband; `t` Unix time measured.

    A calibration measures one deadband for both wheels and gives it to both; the fields stay
    apart for a robot whose wheels do differ when driven together.

    On the tape tyres (2026-12-14) repeated calibrations agreed within 0.01 on the deadbands
    and within 5% on `forward`, but `turn` ranged 10 to 22: turning on the spot moves the
    ground in view too far between pictures for the alignment to follow reliably."""

    left_deadband: float
    right_deadband: float
    forward: float
    turn: float
    t: float


H13: Final = WheelModel(
    left_deadband=0.07, right_deadband=0.07, forward=39.95 / 1.90, turn=2 * np.pi / 0.48, t=0.0
)
"""The old tyres, from h13's three laps: one lap of 39.95 marker sides per 1.90 duty-seconds
above the deadband, a full turn per 0.48 duty-seconds of wheel difference."""


def load_wheels(file: Path) -> WheelModel | None:
    """The calibration saved in `file`, or None if there is none or it does not read."""
    try:
        return WheelModel(**json.loads(file.read_text()))
    except (OSError, ValueError, TypeError):
        return None


def save_wheels(file: Path, model: WheelModel) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(asdict(model), indent=2) + "\n")


class CalibrationError(Exception):
    """A calibration that could not measure; the message says what and why."""


class Racer(Protocol):
    async def send(self, message: ClientMessage) -> None: ...

    def frames(self) -> AsyncGenerator[Frame]: ...


_DEADBAND_STEPS: Final = np.round(np.arange(0.04, 0.2201, 0.01), 3)
_PROBE_S: Final = 0.5
_MOVED: Final = 0.03
"""Turn (radians) or travel (marker sides) over a probe that counts as moving."""
_ABOVE: Final = 0.05
"""Duty above the deadband for the forward and turning moves."""
_SETTLE_S: Final = 0.4
_MEASURE_S: Final = 0.8
_MOST_MISSED: Final = 0.4
"""Share of picture pairs over a move that may fail to align before it is given up."""
_SEND_EVERY_S: Final = 0.05

type Progress = Callable[[str], Awaitable[None]]
type _Look = NDArray[np.float32]


class _Meter:
    """Adds up the motion `PictureOdometry` sees from the newest frames, one comparison at a
    time on a worker thread."""

    def __init__(self, racer: Racer) -> None:
        self._racer = racer
        self._odometry = PictureOdometry()
        self.forward = 0.0
        self.turn = 0.0
        self.covered_s = 0.0
        """Time spanned by the pairs that aligned, over which the motion is added up."""
        self.pairs = 0
        self.misses = 0
        self._latest: Frame | None = None
        self._ready = asyncio.Event()

    async def run(self) -> None:
        reading = asyncio.create_task(self._read())
        try:
            before: tuple[float, _Look] | None = None
            while True:
                await self._ready.wait()
                self._ready.clear()
                frame = self._latest
                assert frame is not None
                look = await asyncio.to_thread(self._look, frame.jpeg)
                if before is not None and look is not None:
                    moved = await asyncio.to_thread(self._odometry.motion, before[1], look)
                    self.pairs += 1
                    if moved is None:
                        self.misses += 1
                    else:
                        self.forward += moved[0]
                        self.turn += moved[1]
                        self.covered_s += frame.t - before[0]
                before = None if look is None else (frame.t, look)
        finally:
            reading.cancel()

    def reading(self) -> tuple[float, float]:
        return self.forward, self.turn

    async def _read(self) -> None:
        async for frame in self._racer.frames():
            self._latest = frame
            self._ready.set()

    def _look(self, jpeg: bytes) -> _Look | None:
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        return None if image is None else self._odometry.feature(image)


async def calibrate(racer: Racer, progress: Progress) -> WheelModel:
    """Measure the wheels with test moves on the spot, telling `progress` what it does.
    Raises CalibrationError when a wheel never moves the robot or the ground cannot be
    followed. The motors are stopped when it returns or raises."""
    meter = _Meter(racer)
    metering = asyncio.create_task(meter.run())
    try:
        await asyncio.sleep(1.0)
        # Both wheels together, as the pilot drives them. One wheel alone, pivoting the robot
        # about the other, measured 0.13 left and 0.09 right on the tape tyres; yet both at
        # the same duty drove straight, so that difference was the pivot's, not the wheels'.
        await progress("Finding where the wheels start to move the robot")
        left = right = await _deadband(racer, meter)
        # Each move is measured both ways and averaged: that halves the noise and cancels a
        # wheel that is stronger one way, and the robot ends where it started.
        left_on, right_on = left + _ABOVE, right + _ABOVE
        await progress("Driving forward and back to measure speed")
        ahead = await _rate(racer, meter, left_on, right_on, which=0)
        back = await _rate(racer, meter, -left_on, -right_on, which=0)
        await progress("Turning on the spot both ways to measure turning")
        clockwise = await _rate(racer, meter, left_on, -right_on, which=1)
        anticlockwise = await _rate(racer, meter, -left_on, right_on, which=1)
        forward, turn = (ahead + back) / 2, (clockwise + anticlockwise) / 2
    finally:
        await racer.send(Drive(0.0, 0.0))
        metering.cancel()
        await asyncio.gather(metering, return_exceptions=True)
    return WheelModel(
        left_deadband=left,
        right_deadband=right,
        forward=forward / _ABOVE,
        # The turning move's wheel difference is twice `_ABOVE`.
        turn=turn / (2 * _ABOVE),
        t=time.time(),
    )


async def _deadband(racer: Racer, meter: _Meter) -> float:
    for duty in _DEADBAND_STEPS:
        start = meter.reading()
        await _hold(racer, duty, duty, _PROBE_S)
        await racer.send(Drive(0.0, 0.0))
        await asyncio.sleep(0.3)
        forward, turn = (b - a for a, b in zip(start, meter.reading(), strict=True))
        if abs(turn) > _MOVED or abs(forward) > _MOVED:
            return float(duty)
    raise CalibrationError(
        f"the wheels did not move the robot up to duty {_DEADBAND_STEPS[-1]:.2f}, or "
        "the camera sees no print to follow"
    )


async def _rate(racer: Racer, meter: _Meter, left: float, right: float, which: int) -> float:
    """Forward (`which` 0, marker sides) or turn (1, radians) per second, measured after
    the robot has settled into the move."""
    await _hold(racer, left, right, _SETTLE_S)
    start, covered, pairs, misses = (
        meter.reading()[which],
        meter.covered_s,
        meter.pairs,
        meter.misses,
    )
    await _hold(racer, left, right, _MEASURE_S)
    moved, covered = meter.reading()[which] - start, meter.covered_s - covered
    pairs, misses = meter.pairs - pairs, meter.misses - misses
    await racer.send(Drive(0.0, 0.0))
    await asyncio.sleep(0.3)
    if pairs == 0 or misses > _MOST_MISSED * pairs or covered <= 0.0:
        raise CalibrationError(
            f"lost the ground while moving ({misses} of {pairs} pictures did not line up): "
            "stand the robot on more print"
        )
    return abs(moved) / covered


async def _hold(racer: Racer, left: float, right: float, seconds: float) -> None:
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while loop.time() < end:
        await racer.send(Drive(left, right))
        await asyncio.sleep(_SEND_EVERY_S)
