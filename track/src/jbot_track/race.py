"""A run started from the phone: the racer runs `jbot-track race` on the robot, and this
reports every step to it as `RunStatus`, which the racer passes on to the phone.

Phases: "placing" until the start line has been in view just ahead for a moment, then
"countdown", then "running" until the laps are done ("finished") or the pilot cannot go on
("failed"). SIGTERM, which the racer sends to stop a run, stops the motors and any recording
on the way out; the racer reports such a run as "stopped".

Preset modes: "follow" and "course" drive the laps; "adaptive" too, finding its own speed
(`AdaptiveSpeed`); "watch" never drives and only shows what the pilot sees until stopped;
"calibrate" measures the wheels on the spot (`wheels.calibrate`), saves them where every
later run reads them, and sends WheelCalibration.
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

from jbot_racing_wire import (
    ClientMessage,
    Drive,
    DriveRecord,
    Frame,
    MapPose,
    PilotView,
    Record,
    RunStatus,
    WheelCalibration,
)
from jbot_station.client import RacerClient
from jbot_track.adaptive import AdaptiveSpeed
from jbot_track.control import Gains
from jbot_track.course import UNMAPPED, CoursePosition, CourseTracker, load_course
from jbot_track.localize import Estimate, Localizer, wheel_motion
from jbot_track.pace import PaceTracker, load_notes
from jbot_track.perception import VIEW, Vote, ground_cells
from jbot_track.pilot import Pilot, PilotError, Progress
from jbot_track.trackmap import load_poster
from jbot_track.wheels import H13, CalibrationError, WheelModel, calibrate, load_wheels, save_wheels

PRESETS_SHIPPED: Final = Path(__file__).resolve().parents[2] / "presets.json"
"""The presets the racer offers, in the track package's directory."""
WHEELS_SAVED: Final = Path(__file__).resolve().parents[2] / "runs" / "wheels.json"
"""Where a calibration keeps the wheels it measured; deploys leave `runs` alone."""
PLACING_TIMEOUT_S: Final = 120.0
STEADY_FRAMES: Final = 15
"""Frames in a row with the start line in view before the countdown starts: half a second."""
COUNTDOWN_S: Final = 3
SECONDS_PER_LAP: Final = 90.0
"""A run that has not done its laps by `laps` times this has failed."""
_REPORT_EVERY_S: Final = 0.2
_LOOK_EVERY_S: Final = 0.15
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
    pace: Path | None = None
    """The pace notes to drive with, for mode "pace"."""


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
        pace=file.parent / str(pace) if (pace := entry.get("pace")) else None,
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

    def wheels(self) -> tuple[float, float]:
        """The duty the motors last reported, (0, 0) before the first State."""
        state = self._racer.state
        return (0.0, 0.0) if state is None else (state.left, state.right)


class _Onlooker:
    """Shows what the pilot sees: on a worker thread, with the newest frame offered at most
    every `_LOOK_EVERY_S` (a localizer step takes about 60 ms on the Nano, longer than a
    frame), places the robot on the poster and cuts the ground ahead into cells, and sends
    both as MapPose and PilotView. Wheel odometry covers the frames it skips."""

    def __init__(self, log: _DriveLog, run: str, look: float, wheels: WheelModel) -> None:
        self._log = log
        self._run = run
        self._look = look
        self._wheels = wheels
        self._localizer = Localizer(load_poster())
        self._step: asyncio.Task[None] | None = None
        self._last_t: float | None = None
        self._line_since_last = False

    def offer(self, picture: MatLike, vote: Vote, start_line: bool) -> None:
        """Raises what a failed step raised."""
        self._line_since_last |= start_line
        if self._step is not None:
            if not self._step.done():
                return
            self._step.result()
        now = asyncio.get_running_loop().time()
        if self._last_t is not None and now - self._last_t < _LOOK_EVERY_S:
            return
        drives = self._log.drives
        forward, turn = (0.0, 0.0)
        if self._last_t is not None:
            forward, turn = wheel_motion(drives, self._last_t, now, self._wheels)
            # Only the command in force at `now` matters from here on.
            del drives[: max(0, len(drives) - 1)]
        self._last_t = now
        line, self._line_since_last = self._line_since_last, False
        self._step = asyncio.create_task(self._show(picture, vote, start_line, forward, turn, line))

    async def close(self) -> None:
        if self._step is not None:
            await self._step

    async def _show(
        self,
        picture: MatLike,
        vote: Vote,
        start_line: bool,
        forward: float,
        turn: float,
        line_since_last: bool,
    ) -> None:
        def work() -> tuple[Estimate, tuple[str, int, int]]:
            estimate = self._localizer.step(picture, forward, turn, line_since_last)
            return estimate, ground_cells(picture)

        estimate, (cells, wide, deep) = await asyncio.to_thread(work)
        left, right = self._log.wheels()
        x_min, x_max = VIEW.x_range
        z_min, z_max = VIEW.z_range
        await self._log.send(
            PilotView(
                run=self._run,
                curvature=vote.curvature,
                quality=vote.quality,
                dash=vote.best_dash,
                start_line=start_line,
                left=left,
                right=right,
                look=self._look,
                scores=",".join(f"{score:.2f}" for score in vote.scores),
                cells=cells,
                cells_wide=wide,
                cells_deep=deep,
                x_min=x_min,
                x_max=x_max,
                z_min=z_min,
                z_max=z_max,
            )
        )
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


async def race(
    url: str,
    preset: Preset,
    laps: int,
    run: str,
    record: bool,
    wheels_file: Path = WHEELS_SAVED,
) -> RunStatus:
    """Run `preset` as its mode says and return the final status (also sent). Driving modes
    use the wheels calibrated in `wheels_file`, if any. Raises PilotError, as `Pilot.run`
    does, after reporting the run failed."""
    stopping = asyncio.current_task()
    assert stopping is not None
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stopping.cancel)
    wheels = load_wheels(wheels_file)
    if wheels is not None:
        gains = replace(
            preset.gains, left_deadband=wheels.left_deadband, right_deadband=wheels.right_deadband
        )
        preset = replace(preset, gains=gains)
    course: CoursePosition = UNMAPPED
    if preset.mode == "adaptive":
        course = AdaptiveSpeed()
    elif preset.course is not None:
        course = CourseTracker(load_course(preset.course))
    elif preset.pace is not None:
        course = PaceTracker(load_notes(preset.pace))
    async with RacerClient(url) as client:
        racer = _DriveLog(client)
        onlooker = _Onlooker(racer, run, preset.gains.look, wheels or H13)
        report = _Reporter(racer, _first_status(run, preset, laps))
        if preset.mode == "calibrate":
            # Not under a Pilot: it would take every frame the calibration watches.
            await asyncio.sleep(_WARM_UP_S)
            try:
                return await _calibrate(racer, report, wheels_file)
            except PilotError as error:
                await report.update(phase="failed", message=str(error))
                raise
        async with Pilot(racer) as pilot:
            await asyncio.sleep(_WARM_UP_S)
            try:
                if preset.mode == "watch":
                    return await _watch(pilot, preset, report, onlooker)
                return await _race(
                    racer, pilot, onlooker, preset, laps, run, record, course, report
                )
            except PilotError as error:
                await report.update(phase="failed", message=str(error))
                raise
            finally:
                await onlooker.close()


def _first_status(run: str, preset: Preset, laps: int) -> RunStatus:
    placing = preset.mode not in ("calibrate", "watch")
    return RunStatus(
        run=run,
        preset=preset.name,
        phase="placing" if placing else "running",
        message=(
            "Place the robot just behind the start line, facing along the track"
            if placing
            else "Starting"
        ),
        laps=laps,
        lap=0,
        losses=0,
        elapsed_s=0.0,
        last_lap_s=0.0,
        best_lap_s=0.0,
        start_line=False,
        curvature=0.0,
        quality=0.0,
    )


async def _calibrate(racer: _DriveLog, report: _Reporter, wheels_file: Path) -> RunStatus:
    await racer.send(report.status)

    async def tell(step: str) -> None:
        await report.update(message=step)

    try:
        wheels = await calibrate(racer, tell)
    except CalibrationError as error:
        raise PilotError(str(error)) from None
    save_wheels(wheels_file, wheels)
    await racer.send(
        WheelCalibration(
            run=report.status.run,
            left_deadband=wheels.left_deadband,
            right_deadband=wheels.right_deadband,
            forward=wheels.forward,
            turn=wheels.turn,
            t=wheels.t,
        )
    )
    await report.update(
        phase="finished",
        message=(
            f"Wheels start at {wheels.left_deadband:.2f} (left) and "
            f"{wheels.right_deadband:.2f} (right)"
        ),
    )
    print(json.dumps({"wheels": asdict(wheels)}), flush=True)
    return report.status


async def _watch(pilot: Pilot, preset: Preset, report: _Reporter, onlooker: _Onlooker) -> RunStatus:
    await report.update(message="Showing what the pilot sees")
    async with aclosing(pilot.look(preset.gains)) as votes:
        async for picture, vote, line in votes:
            onlooker.offer(picture, vote, line)
            await report.update(start_line=line, curvature=vote.curvature, quality=vote.quality)
    return report.status


async def _race(
    racer: _DriveLog,
    pilot: Pilot,
    onlooker: _Onlooker,
    preset: Preset,
    laps: int,
    run: str,
    record: bool,
    course: CoursePosition,
    report: _Reporter,
) -> RunStatus:
    await racer.send(report.status)
    await _wait_for_placing(pilot, preset, report, onlooker)
    if record:
        await racer.send(Record(on=True, label=run))
    try:
        return await _drive(pilot, preset, laps, course, report, onlooker)
    finally:
        if record:
            await racer.send(Record(on=False, label=run))


def _speed(course: CoursePosition) -> str:
    return f", speed x{course.factor:.2f}" if isinstance(course, AdaptiveSpeed) else ""


async def _wait_for_placing(
    pilot: Pilot, preset: Preset, report: _Reporter, onlooker: _Onlooker
) -> None:
    try:
        await asyncio.wait_for(_until_placed(pilot, preset, report, onlooker), PLACING_TIMEOUT_S)
    except TimeoutError:
        raise PilotError(
            f"the start line was not in view for {PLACING_TIMEOUT_S:g} s; place the robot "
            "just behind it"
        ) from None
    for left in range(COUNTDOWN_S, 0, -1):
        await report.update(phase="countdown", message=f"Starting in {left}")
        await asyncio.sleep(1.0)


async def _until_placed(
    pilot: Pilot, preset: Preset, report: _Reporter, onlooker: _Onlooker
) -> None:
    steady = 0
    async with aclosing(pilot.look(preset.gains)) as votes:
        async for picture, vote, line in votes:
            onlooker.offer(picture, vote, line)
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
    onlooker: _Onlooker,
) -> RunStatus:
    await report.update(phase="running", message=f"{preset.name}: lap 1 of {laps}")

    async def heard(progress: Progress) -> None:
        onlooker.offer(progress.picture, progress.vote, progress.start_line)
        times = _lap_times(progress.crossings)
        lap = len(progress.crossings)
        await report.update(
            lap=lap,
            losses=progress.losses,
            elapsed_s=progress.t,
            last_lap_s=times[-1] if times else 0.0,
            best_lap_s=min(times) if times else 0.0,
            start_line=progress.start_line,
            curvature=progress.vote.curvature,
            quality=progress.vote.quality,
            message=f"{preset.name}: lap {min(lap + 1, laps)} of {laps}{_speed(course)}",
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
