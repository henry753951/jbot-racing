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
from contextlib import aclosing
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Final, cast

from jbot_racing_wire import Record, RunStatus
from jbot_station.client import RacerClient
from jbot_track.control import Gains
from jbot_track.course import UNMAPPED, CoursePosition, CourseTracker, load_course
from jbot_track.pilot import Pilot, PilotError, Progress

PRESETS_SHIPPED: Final = Path(__file__).resolve().parents[2] / "presets.json"
"""The presets the racer offers, in the track package's directory."""
PLACING_TIMEOUT_S: Final = 120.0
STEADY_FRAMES: Final = 15
"""Frames in a row with the start line in view before the countdown starts: half a second."""
COUNTDOWN_S: Final = 3
SECONDS_PER_LAP: Final = 90.0
"""A run that has not done its laps by `laps` times this has failed."""
_REPORT_EVERY_S: Final = 0.2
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


class _Reporter:
    """Sends RunStatus: at once on a change of phase, lap or losses, else at most every
    `_REPORT_EVERY_S`."""

    def __init__(self, racer: RacerClient, status: RunStatus) -> None:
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
    async with RacerClient(url) as racer, Pilot(racer) as pilot:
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
            await _wait_for_placing(pilot, preset, report)
            if record:
                await racer.send(Record(on=True, label=run))
            try:
                return await _drive(pilot, preset, laps, course, report)
            finally:
                if record:
                    await racer.send(Record(on=False, label=run))
        except PilotError as error:
            await report.update(phase="failed", message=str(error))
            raise


async def _wait_for_placing(pilot: Pilot, preset: Preset, report: _Reporter) -> None:
    try:
        await asyncio.wait_for(_until_placed(pilot, preset, report), PLACING_TIMEOUT_S)
    except TimeoutError:
        raise PilotError(
            f"the start line was not in view for {PLACING_TIMEOUT_S:g} s; place the robot "
            "just behind it"
        ) from None
    for left in range(COUNTDOWN_S, 0, -1):
        await report.update(phase="countdown", message=f"Starting in {left}")
        await asyncio.sleep(1.0)


async def _until_placed(pilot: Pilot, preset: Preset, report: _Reporter) -> None:
    steady = 0
    async with aclosing(pilot.look(preset.gains)) as votes:
        async for vote, line in votes:
            steady = steady + 1 if line else 0
            await report.update(start_line=line, curvature=vote.curvature, quality=vote.quality)
            if steady >= STEADY_FRAMES:
                return


async def _drive(
    pilot: Pilot, preset: Preset, laps: int, course: CoursePosition, report: _Reporter
) -> RunStatus:
    await report.update(phase="running", message=f"{preset.name}: lap 1 of {laps}")

    async def heard(progress: Progress) -> None:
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
