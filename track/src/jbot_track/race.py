"""A run started from the phone: the racer runs `jbot-track race` on the robot, and this
reports every step to it as `RunStatus`, which the racer passes on to the phone.

Phases: "placing" until the start line has been in view just ahead for a moment, then
"countdown", then "running" until the laps are done ("finished") or the pilot cannot go on
("failed"). SIGTERM, which the racer sends to stop a run, stops the motors and any recording
on the way out; the racer reports such a run as "stopped".
"""

import asyncio
import json
import signal
import time
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Final, cast

from cv2.typing import MatLike

from jbot_racing_wire import ClientMessage, Drive, DriveRecord, Frame, MapPose, Record, RunStatus
from jbot_station.client import RacerClient
from jbot_track.control import Gains
from jbot_track.course import UNMAPPED, CoursePosition, CourseTracker, load_course
from jbot_track.localize import Localizer, wheel_motion
from jbot_track.pilot import Pilot, PilotError, Progress
from jbot_track.trackmap import load_poster

PRESETS_SHIPPED: Final = Path(__file__).resolve().parents[2] / "presets.json"
"""The presets the racer offers, in the track package's directory."""
PLACING_TIMEOUT_S: Final = 120.0
STEADY_FRAMES: Final = 15
"""Frames in a row with the start line in view before the countdown starts: half a second."""
COUNTDOWN_S: Final = 3
SECONDS_PER_LAP: Final = 90.0
"""A run that has not done its laps by `laps` times this has failed."""
_REPORT_EVERY_S: Final = 0.2
_LOCATE_EVERY_S: Final = 0.15
"""On the Nano a localizer running back to back slows the pilot's vote from 12 to 18 ms
(median; 16 to 31 ms at p90), so it gets a step at most this often."""
_WARM_UP_S: Final = 0.8


class PresetError(Exception):
    """A preset that is missing or malformed; the message says which."""


@dataclass(frozen=True)
class Preset:
    name: str
    mode: str
    description: str
    gains: Gains
    course: Path | None
    """The learned course to drive with, for mode "course"."""


def load_preset(file: Path, name: str) -> Preset:
    """The preset called `name` in `file` (see `presets.json` in this package's directory).
    Gains not given keep their defaults; a relative course path is relative to `file`."""
    try:
        entries = cast(list[dict[str, object]], json.loads(file.read_text()))
    except (OSError, ValueError) as error:
        raise PresetError(f"presets in {file}: {error}") from None
    entry = next((e for e in entries if e.get("name") == name), None)
    if entry is None:
        raise PresetError(f"no preset {name!r} in {file}")
    given = cast(dict[str, float], entry.get("gains") or {})
    known = {field.name for field in fields(Gains)}
    if unknown := set(given) - known:
        raise PresetError(f"preset {name!r}: unknown gains {sorted(unknown)}")
    course = entry.get("course")
    return Preset(
        name=name,
        mode=str(entry.get("mode", "follow")),
        description=str(entry.get("description", "")),
        gains=replace(Gains(), **given),
        course=file.parent / str(course) if course else None,
    )


class _DriveLog:
    """The racer, keeping the Drive commands sent to it with their times on the event loop's
    clock, for wheel odometry."""

    def __init__(self, racer: RacerClient) -> None:
        self._racer = racer
        self.drives: list[DriveRecord] = []

    async def send(self, message: ClientMessage) -> None:
        if isinstance(message, Drive):
            now = asyncio.get_running_loop().time()
            self.drives.append(DriveRecord(now, message.left, message.right))
        await self._racer.send(message)

    def frames(self) -> AsyncGenerator[Frame]:
        return self._racer.frames()


class _MapFollower:
    """Places the robot on the poster on a worker thread, with the newest frame offered at
    most every `_LOCATE_EVERY_S` (a step takes about 60 ms on the Nano, longer than a frame),
    and sends each place as MapPose. Wheel odometry covers the frames it skips."""

    def __init__(self, log: _DriveLog, run: str) -> None:
        self._log = log
        self._run = run
        self._localizer = Localizer(load_poster())
        self._step: asyncio.Task[None] | None = None
        self._last_t: float | None = None
        self._line_since_last = False

    def offer(self, picture: MatLike, start_line: bool) -> None:
        """Raises what a failed step raised."""
        self._line_since_last |= start_line
        if self._step is not None:
            if not self._step.done():
                return
            self._step.result()
        now = asyncio.get_running_loop().time()
        if self._last_t is not None and now - self._last_t < _LOCATE_EVERY_S:
            return
        drives = self._log.drives
        forward, turn = (0.0, 0.0)
        if self._last_t is not None:
            forward, turn = wheel_motion(drives, self._last_t, now)
            # Only the command in force at `now` matters from here on.
            del drives[: max(0, len(drives) - 1)]
        self._last_t = now
        line, self._line_since_last = self._line_since_last, False
        self._step = asyncio.create_task(self._locate(picture, forward, turn, line))

    async def close(self) -> None:
        if self._step is not None:
            await self._step

    async def _locate(self, picture: MatLike, forward: float, turn: float, line: bool) -> None:
        estimate = await asyncio.to_thread(self._localizer.step, picture, forward, turn, line)
        await self._log.send(
            MapPose(
                run=self._run,
                x=estimate.x,
                y=estimate.y,
                heading=estimate.heading,
                s=estimate.s,
                fit=estimate.fit,
            )
        )


class _Reporter:
    """Sends RunStatus: at once on a change of phase, lap or losses, else at most every
    `_REPORT_EVERY_S`."""

    def __init__(self, racer: _DriveLog, status: RunStatus) -> None:
        self._racer = racer
        self.status = status
        self._sent_at = 0.0

    async def update(self, **changes: object) -> None:
        before = self.status
        self.status = replace(before, **changes)  # pyright: ignore[reportArgumentType]
        urgent = (self.status.phase, self.status.lap, self.status.losses) != (
            before.phase,
            before.lap,
            before.losses,
        )
        now = time.monotonic()
        if urgent or now - self._sent_at >= _REPORT_EVERY_S:
            self._sent_at = now
            await self._racer.send(self.status)


async def race(url: str, preset: Preset, laps: int, run: str, record: bool) -> RunStatus:
    """Wait for the robot to be placed on the start line, count down, drive `laps` laps and
    return the final status (also sent). Raises PilotError, as `Pilot.run` does, after
    reporting the run failed."""
    stopping = asyncio.current_task()
    assert stopping is not None
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stopping.cancel)
    course: CoursePosition = UNMAPPED
    if preset.course is not None:
        course = CourseTracker(load_course(preset.course))
    async with RacerClient(url) as client:
        racer = _DriveLog(client)
        follower = _MapFollower(racer, run)
        async with Pilot(racer) as pilot:
            return await _race(racer, pilot, follower, preset, laps, run, record, course)


async def _race(
    racer: _DriveLog,
    pilot: Pilot,
    follower: _MapFollower,
    preset: Preset,
    laps: int,
    run: str,
    record: bool,
    course: CoursePosition,
) -> RunStatus:
    report = _Reporter(
        racer,
        RunStatus(
            run=run,
            preset=preset.name,
            phase="placing",
            message="Place the robot just behind the start line, facing along the track",
            laps=laps,
            lap=0,
            losses=0,
            elapsed_s=0.0,
            last_lap_s=0.0,
            best_lap_s=0.0,
            start_line=False,
            curvature=0.0,
            quality=0.0,
        ),
    )
    try:
        await asyncio.sleep(_WARM_UP_S)
        await racer.send(report.status)
        await _wait_for_placing(pilot, preset, report, follower)
        if record:
            await racer.send(Record(on=True, label=run))
        try:
            return await _drive(pilot, preset, laps, course, report, follower)
        finally:
            if record:
                await racer.send(Record(on=False, label=run))
            await follower.close()
    except PilotError as error:
        await report.update(phase="failed", message=str(error))
        raise


async def _wait_for_placing(
    pilot: Pilot, preset: Preset, report: _Reporter, follower: _MapFollower
) -> None:
    try:
        await asyncio.wait_for(_until_placed(pilot, preset, report, follower), PLACING_TIMEOUT_S)
    except TimeoutError:
        raise PilotError(
            f"the start line was not in view for {PLACING_TIMEOUT_S:g} s; place the robot "
            "just behind it"
        ) from None
    for left in range(COUNTDOWN_S, 0, -1):
        await report.update(phase="countdown", message=f"Starting in {left}")
        await asyncio.sleep(1.0)


async def _until_placed(
    pilot: Pilot, preset: Preset, report: _Reporter, follower: _MapFollower
) -> None:
    steady = 0
    async with aclosing(pilot.look(preset.gains)) as votes:
        async for picture, vote, line in votes:
            follower.offer(picture, line)
            steady = steady + 1 if line else 0
            await report.update(start_line=line, curvature=vote.curvature, quality=vote.quality)
            if steady >= STEADY_FRAMES:
                return


async def _drive(
    pilot: Pilot,
    preset: Preset,
    laps: int,
    course: CoursePosition,
    report: _Reporter,
    follower: _MapFollower,
) -> RunStatus:
    await report.update(phase="running", message=f"{preset.name}: lap 1 of {laps}")

    async def heard(progress: Progress) -> None:
        follower.offer(progress.picture, progress.start_line)
        times = _lap_times(progress.crossings)
        lap = len(progress.crossings)
        await report.update(
            lap=lap,
            losses=progress.losses,
            elapsed_s=progress.t,
            last_lap_s=times[-1] if times else 0.0,
            best_lap_s=min(times) if times else 0.0,
            start_line=progress.start_line,
            curvature=progress.curvature,
            quality=progress.quality,
            message=f"{preset.name}: lap {min(lap + 1, laps)} of {laps}",
        )

    finished = await pilot.run(
        preset.gains, laps * SECONDS_PER_LAP, laps=laps, course=course, progress=heard
    )
    times = _lap_times(finished.crossings)
    done = len(finished.crossings) >= laps
    summary = (
        f"{len(times)} laps in {sum(times):.1f} s, best {min(times):.1f} s"
        if times
        else "no lap completed"
    )
    await report.update(
        phase="finished" if done else "failed",
        message=summary if done else f"time limit reached: {summary}",
        lap=len(finished.crossings),
        losses=len(finished.loss_times),
        elapsed_s=finished.seconds,
        last_lap_s=times[-1] if times else 0.0,
        best_lap_s=min(times) if times else 0.0,
    )
    print(json.dumps({"preset": preset.name, **asdict(finished.summary())}), flush=True)
    return report.status


def _lap_times(crossings: list[float]) -> list[float]:
    """Seconds per lap: the robot starts just behind the line, so the first lap runs from
    the start to the first crossing."""
    return [b - a for a, b in zip([0.0, *crossings], crossings, strict=False)]
