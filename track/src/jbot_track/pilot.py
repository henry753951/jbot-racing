"""Closed-loop road following from the laptop: camera frames in over the racer's WebSocket,
`Drive` out, one command per frame."""

import asyncio
import math
from collections import deque
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Final, Protocol, Self

import cv2
import numpy as np
from cv2.typing import MatLike

from jbot_racing_wire import ClientMessage, Drive, Frame
from jbot_station.client import RacerConnectionError
from jbot_track.control import Command, Gains, command_for
from jbot_track.course import UNMAPPED, CoursePosition
from jbot_track.perception import ArcVoter, Vote, draw_vote

FRAME_TIMEOUT_S: Final = 2.0
LOST_QUALITY: Final = 0.25
"""A vote below this quality is off the road."""
NO_DASH: Final = 0.03
"""A winning arc with less dash support than this has no dashes under it."""
NO_DASH_FRAMES: Final = 10
"""After this many frames in a row with no dashes the robot is in the wrong corridor."""
HOLD_TURN: Final = 1.0
"""In a turn at least this tight (1 / marker side), a frame without dashes keeps the turn: the
dashes have left the view on the inside, and the clear ground left in view is the outside."""
HOLD_FRAMES: Final = 45
"""How many frames in a row a tight turn is kept without dashes (about 1.5 s) before the
robot counts as off the road."""
HOLD_PIVOT: Final = 2.0
"""The curvature a kept turn tightens to, 1 / marker side: enough to stop the inner wheel, so
the robot pivots on it and sweeps the camera back over the road. Kept at 1.1 it drove an arc
off the poster instead."""
HOLD_RELEASE_DASH: Final = 0.3
"""In a kept turn, dash support below which a vote for the other side is still a stray dash
of another stretch of road, not the road ahead."""
LOST_FRAMES: Final = 5
"""This many off-road frames in a row are a loss."""
UNDO_S: Final = 1.5
"""How much of the latest driving a loss undoes."""
SNAP_EVERY: Final = 15
MIN_LAP_S: Final = 5.0
"""A start line seen sooner than this after the start or the last crossing is the same one."""
PAST_LINE_S: Final = 1.0
"""With `laps`, how long the pilot drives on after the last crossing, so the robot clears the
line it saw ahead."""

_STOP: Final = Drive(0.0, 0.0)
_UNDO_SETTLE_S: Final = 0.2
_AFTER_UNDO_S: Final = 0.3


class Racer(Protocol):
    """What the pilot needs of `jbot_station.client.RacerClient`."""

    async def send(self, message: ClientMessage) -> None: ...

    def frames(self) -> AsyncGenerator[Frame]: ...


class PilotError(Exception):
    """The pilot cannot go on; the message says why in one line."""


@dataclass(frozen=True)
class Step:
    """One frame the pilot drove on. Seconds since the run started, marker sides, duty."""

    t: float
    seq: int
    lateral: float | None
    best_dash: float
    raw_curvature: float
    curvature: float
    quality: float
    left: float
    right: float
    segment: int | None
    """The course segment the robot was in, counted from the start line; None off the map."""


@dataclass(frozen=True)
class Progress:
    """Where a run is, after each frame: seconds since it started, the start-line crossings
    so far (seconds since the start), the losses so far, the frame's vote, whether it counts
    as the start line and the frame itself, decoded."""

    t: float
    crossings: list[float]
    losses: int
    vote: Vote
    start_line: bool
    picture: MatLike


type ProgressReport = Callable[[Progress], Awaitable[None]]


@dataclass(frozen=True)
class Summary:
    """How a run went. `rms_lateral` is in marker sides (1.0 when no dash was ever seen),
    `jitter` the mean change of curvature per frame (1.0 for under three frames),
    `mean_drive` the mean of both wheels' duty."""

    seconds: float
    losses: int
    frames: int
    mean_quality: float
    rms_lateral: float
    jitter: float
    mean_drive: float
    crossings: list[float]
    """When the start line came into view just ahead, seconds since the run started."""


@dataclass(frozen=True)
class Run:
    """One call of `Pilot.run`: its length in seconds, the frames it drove on, the times of
    its losses and of its start-line crossings, all in seconds since it started."""

    seconds: float
    steps: list[Step]
    loss_times: list[float]
    crossings: list[float]

    def summary(self) -> Summary:
        laterals = [step.lateral for step in self.steps if step.lateral is not None]
        curvatures = [step.curvature for step in self.steps]
        return Summary(
            seconds=self.seconds,
            losses=len(self.loss_times),
            frames=len(self.steps),
            mean_quality=_mean([step.quality for step in self.steps]),
            rms_lateral=math.sqrt(_mean([x * x for x in laterals])) if laterals else 1.0,
            jitter=float(np.mean(np.abs(np.diff(curvatures)))) if len(curvatures) > 2 else 1.0,
            mean_drive=_mean([(step.left + step.right) / 2 for step in self.steps]),
            crossings=self.crossings,
        )


class Pilot:
    """Drives the racer along the road. Use it as `async with Pilot(racer) as pilot:`: while
    the block runs, camera video is on and the latest frame is kept; leaving it stops the
    motors and turns video off.

    `snaps`, if given, is a directory that gets every 15th frame beside its bird's-eye vote.
    """

    def __init__(self, racer: Racer, snaps: Path | None = None) -> None:
        self._racer = racer
        self._snaps = snaps
        self._latest: Frame | None = None
        self._fresh = asyncio.Event()
        self._pump: asyncio.Task[None] | None = None
        self._history: deque[tuple[float, float, float]] = deque()

    async def __aenter__(self) -> Self:
        self._pump = asyncio.create_task(self._receive_frames())
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        assert self._pump is not None
        self._pump.cancel()
        # `wait` rather than `await`: whatever ended the pump early has already reached the
        # caller through `_next_frame`, and a cancellation of this task must still go through.
        await asyncio.wait([self._pump])
        if not self._pump.cancelled():
            self._pump.exception()
        if not isinstance(exc, RacerConnectionError):
            await self._racer.send(_STOP)

    async def run(
        self,
        gains: Gains,
        seconds: float,
        undo: bool = True,
        laps: int | None = None,
        course: CoursePosition = UNMAPPED,
        progress: ProgressReport | None = None,
    ) -> Run:
        """Follow the road for `seconds`, then stop; with `laps`, stop sooner, `PAST_LINE_S`
        after the start line has come into view that many times (a line in view within
        `MIN_LAP_S` of the start is the one the robot starts on and does not count). On a
        loss, back out along the last `UNDO_S` of driving (`undo`) and carry on, or end the
        run there. `course` hears of the line, the losses and every frame driven, and gives
        the gains each command is made with; `progress`, if given, hears after every frame.
        Raises PilotError when no frame arrives for
        `FRAME_TIMEOUT_S`."""
        loop = asyncio.get_running_loop()
        voter = ArcVoter(length=gains.look, unknown=gains.unknown, reach=gains.reach)
        start = loop.time()
        steps: list[Step] = []
        loss_times: list[float] = []
        crossings: list[float] = []
        on_line = False
        self._history.clear()
        seq = -1
        curvature: float | None = None
        command: Command | None = None
        command_at = start
        off_road = 0
        no_dash = 0
        sent: tuple[float, float, float] | None = None
        while loop.time() - start < seconds:
            frame = await self._next_frame(after=seq)
            seq = frame.seq
            image = cv2.imdecode(np.frombuffer(frame.jpeg, np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise PilotError(f"frame {frame.seq} is not a JPEG")
            inside = 0.0 if curvature is None else gains.hug * max(-1.0, min(1.0, curvature))
            vote = voter.vote(image, curvature, gains.smooth, inside)
            now = loop.time()
            line = _is_start_line(vote)
            if line and not on_line:
                if now - start - _last(crossings) >= MIN_LAP_S:
                    crossings.append(now - start)
                    course.line()
                elif not crossings:
                    course.start()
            on_line = line
            if progress is not None:
                await progress(
                    Progress(
                        now - start,
                        crossings,
                        len(loss_times),
                        vote,
                        line,
                        image,
                    )
                )
            if (
                laps is not None
                and len(crossings) >= laps
                and now - start - crossings[-1] >= PAST_LINE_S
            ):
                break
            tight = curvature is not None and abs(curvature) >= HOLD_TURN
            stray = (
                curvature is not None
                and tight
                and no_dash > 0
                and vote.curvature * curvature < 0
                and vote.best_dash < HOLD_RELEASE_DASH
            )
            no_dash = no_dash + 1 if vote.best_dash < NO_DASH or stray else 0
            if tight and no_dash > 0:
                lost = no_dash >= HOLD_FRAMES
            else:
                lost = vote.quality < LOST_QUALITY or no_dash >= NO_DASH_FRAMES
            if lost:
                off_road += 1
                self._close(sent, now)
                sent = None
                await self._racer.send(_STOP)
                # The wheels are stopped now: the next command ramps up from rest.
                command = None
                command_at = now
                if off_road >= LOST_FRAMES:
                    loss_times.append(now - start)
                    course.lose()
                    if not undo:
                        break
                    await self._undo()
                    off_road = no_dash = 0
                    curvature = None
                    command_at = loop.time()
                continue
            off_road = 0
            wanted = vote.curvature
            if no_dash > 0 and curvature is not None and abs(curvature) >= HOLD_TURN:
                wanted = math.copysign(max(abs(curvature), HOLD_PIVOT), curvature)
            curvature = (
                wanted
                if curvature is None
                else gains.alpha * wanted + (1 - gains.alpha) * curvature
            )
            course.step(curvature, now - command_at, command)
            placed = course.gains(gains)
            command = command_for(placed, curvature + placed.turn_in, command, now - command_at)
            command_at = now
            self._close(sent, now)
            await self._racer.send(Drive(command.left, command.right))
            sent = (command.left, command.right, now)
            steps.append(
                Step(
                    t=now - start,
                    seq=frame.seq,
                    lateral=vote.lateral,
                    best_dash=vote.best_dash,
                    raw_curvature=vote.curvature,
                    curvature=curvature,
                    quality=vote.quality,
                    left=command.left,
                    right=command.right,
                    segment=course.segment,
                )
            )
            if self._snaps is not None and frame.seq % SNAP_EVERY == 0:
                self._snap(frame.seq, image, voter, vote)
        await self._racer.send(_STOP)
        return Run(
            seconds=loop.time() - start, steps=steps, loss_times=loss_times, crossings=crossings
        )

    async def look(self, gains: Gains) -> AsyncGenerator[tuple[MatLike, Vote, bool]]:
        """Vote on every fresh frame without driving: each decoded frame, its vote and whether
        it shows the start line just ahead, as `run` counts one. Raises PilotError as `run`
        does."""
        voter = ArcVoter(length=gains.look, unknown=gains.unknown, reach=gains.reach)
        seq = -1
        while True:
            frame = await self._next_frame(after=seq)
            seq = frame.seq
            image = cv2.imdecode(np.frombuffer(frame.jpeg, np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise PilotError(f"frame {frame.seq} is not a JPEG")
            vote = voter.vote(image)
            yield image, vote, _is_start_line(vote)

    def _close(self, sent: tuple[float, float, float] | None, now: float) -> None:
        """Put the command sent at `sent[2]`, which held until `now`, into the history."""
        if sent is not None:
            left, right, at = sent
            self._history.append((left, right, now - at))

    async def _undo(self) -> None:
        """Replay the last `UNDO_S` of commands negated, newest first: back out the way the
        robot came, which is road it saw."""
        await self._racer.send(_STOP)
        await asyncio.sleep(_UNDO_SETTLE_S)
        replay: list[tuple[float, float, float]] = []
        spent = 0.0
        while self._history and spent < UNDO_S:
            left, right, held = self._history.pop()
            replay.append((-left, -right, held))
            spent += held
        for left, right, held in replay:
            await self._racer.send(Drive(left, right))
            await asyncio.sleep(held)
        await self._racer.send(_STOP)
        self._history.clear()
        await asyncio.sleep(_AFTER_UNDO_S)

    async def _receive_frames(self) -> None:
        try:
            async with aclosing(self._racer.frames()) as frames:
                async for frame in frames:
                    self._latest = frame
                    self._fresh.set()
        finally:
            self._fresh.set()

    async def _next_frame(self, after: int) -> Frame:
        assert self._pump is not None, "use Pilot in `async with`"
        try:
            async with asyncio.timeout(FRAME_TIMEOUT_S):
                while self._latest is None or self._latest.seq <= after:
                    if self._pump.done():
                        self._pump.result()
                        raise PilotError("the camera stream ended")
                    self._fresh.clear()
                    await self._fresh.wait()
        except TimeoutError:
            raise PilotError(f"no camera frame for {FRAME_TIMEOUT_S:g} s") from None
        return self._latest

    def _snap(self, seq: int, image: MatLike, voter: ArcVoter, vote: Vote) -> None:
        assert self._snaps is not None
        view = draw_vote(image, voter, vote)
        height = image.shape[0]
        view = cv2.resize(view, (height * 4 // 3, height))
        cv2.imwrite(str(self._snaps / f"{seq:06d}.jpg"), np.hstack([image, view]))


def _is_start_line(vote: Vote) -> bool:
    # Off the road, dark ground ahead is the floor, not the line.
    return vote.start_line and vote.quality >= LOST_QUALITY and vote.best_dash >= NO_DASH


def _last(crossings: list[float]) -> float:
    return crossings[-1] if crossings else 0.0


def _mean(values: list[float]) -> float:
    return float(np.mean(values)) if values else 0.0
