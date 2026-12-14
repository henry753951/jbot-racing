import argparse
import asyncio
import json
import os
import sys
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any, Final

from jbot_racing_wire import LOG_NAME, Record
from jbot_station.cli import DEFAULT_RACER, racer_url
from jbot_station.client import RacerClient, RacerConnectionError, RacerError
from jbot_track.control import Gains
from jbot_track.course import (
    UNMAPPED,
    CourseError,
    CourseLearner,
    CoursePosition,
    CourseTracker,
    load_course,
    save_course,
)
from jbot_track.pace import PaceLearner, PaceTracker, load_notes, save_notes
from jbot_track.pilot import Pilot, PilotError
from jbot_track.race import PRESETS_SHIPPED, PresetError, load_preset, race
from jbot_track.replay import write_video
from jbot_track.tune import TUNABLE, Trial, tune

# Video turns on as the pilot starts; the first frames may have waited in a buffer.
_WARM_UP_S: Final = 0.8


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "replay":
        return _replay(args)
    try:
        url = racer_url(args.racer)
    except ValueError as error:
        parser.error(f"--racer: {error}")
    commands = {"follow": _follow, "tune": _tune, "race": _race}
    try:
        asyncio.run(commands[args.command](url, args))
    except (PilotError, RacerError, RacerConnectionError, CourseError, PresetError) as error:
        print(f"jbot-track: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("jbot-track: interrupted", file=sys.stderr)
        return 130
    except asyncio.CancelledError:
        # `race` on SIGTERM: the motors and the recording are stopped on the way out.
        print("jbot-track: stopped", file=sys.stderr)
        return 143
    return 0


async def _follow(url: str, args: argparse.Namespace) -> None:
    gains = _gains(args)
    if args.snaps is not None:
        args.snaps.mkdir(parents=True, exist_ok=True)
    learn_to: Path | None = args.learn
    learner = CourseLearner() if learn_to is not None else None
    course: CoursePosition = UNMAPPED
    if args.course is not None:
        course = CourseTracker(load_course(args.course))
    elif learner is not None:
        course = learner
    learn_pace_to: Path | None = args.learn_pace
    pace_learner = PaceLearner() if learn_pace_to is not None else None
    if args.pace is not None:
        course = PaceTracker(load_notes(args.pace))
    elif pace_learner is not None:
        course = pace_learner
    async with _piloting(url, args.record, args.snaps) as pilot:
        run = await pilot.run(
            gains, args.seconds, undo=not args.no_undo, laps=args.laps, course=course
        )
    print(json.dumps({"gains": asdict(gains), **asdict(run.summary())}))
    if args.log is not None:
        args.log.write_text(json.dumps([asdict(step) for step in run.steps]))
    if pace_learner is not None and learn_pace_to is not None:
        save_notes(pace_learner.notes(), learn_pace_to)
        print(f"pace notes: a lap of {pace_learner.notes().lap:.3f} command-seconds")
    if learner is not None and learn_to is not None:
        learned = learner.course()
        save_course(learned, learn_to)
        print(f"learned {len(learned.segments)} segments from {learner.laps} laps:")
        for index, segment in enumerate(learned.segments):
            print(f"{index:3d}  {segment.kind:8s}  {segment.length:.3f}")


async def _race(url: str, args: argparse.Namespace) -> None:
    preset = load_preset(args.presets, args.preset)
    await race(url, preset, args.laps, args.run, args.record)


async def _tune(url: str, args: argparse.Namespace) -> None:
    trials: list[Trial] = []

    def report(trial: Trial) -> None:
        trials.append(trial)
        print(json.dumps(_trial_json(trial)), flush=True)
        best = min(trials, key=lambda trial: trial.cost)
        # Rewritten after every trial, so an interrupted search keeps what it measured.
        args.out.write_text(
            json.dumps(
                {"best": _trial_json(best), "trials": [_trial_json(t) for t in trials]}, indent=1
            )
        )

    async with _piloting(url, args.record, None) as pilot:
        best = await tune(pilot, _gains(args), args.params, args.rounds, args.seconds, report)
    print(f"best: {json.dumps(asdict(best.gains))} cost {best.cost:.3f}")


@asynccontextmanager
async def _piloting(url: str, record: str | None, snaps: Path | None) -> AsyncGenerator[Pilot]:
    async with RacerClient(url) as racer, Pilot(racer, snaps) as pilot:
        await asyncio.sleep(_WARM_UP_S)
        if record is not None:
            await racer.send(Record(on=True, label=record))
        try:
            yield pilot
        finally:
            if record is not None:
                await racer.send(Record(on=False, label=record))


def _replay(args: argparse.Namespace) -> int:
    run: Path = args.run
    if not (run / LOG_NAME).exists():
        print(f"jbot-track: {run} has no {LOG_NAME}", file=sys.stderr)
        return 1
    out: Path = args.out if args.out is not None else run.with_suffix(".mp4")
    steps = write_video(run, out, every=args.every)
    fits = [step.estimate.fit for step in steps]
    good = sum(fit > 1.6 for fit in fits) / max(len(fits), 1)
    print(f"{out}: {len(steps)} frames, {good:.0%} matched the map well")
    return 0


def _trial_json(trial: Trial) -> dict[str, Any]:
    return {"gains": asdict(trial.gains), "cost": trial.cost, **asdict(trial.summary)}


def _gains(args: argparse.Namespace) -> Gains:
    given = {
        field.name: getattr(args, field.name)
        for field in fields(Gains)
        if getattr(args, field.name) is not None
    }
    return Gains(**given)


def _positive(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}") from None
    if value <= 0:
        raise argparse.ArgumentTypeError(f"must be positive, got {text}")
    return value


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--seconds", type=_positive, default=8.0, help="per run or trial (default: %(default)s)"
    )
    common.add_argument("--record", metavar="LABEL", help="record a run on the robot meanwhile")
    defaults = Gains()
    gains = common.add_argument_group("gains", "default: the best measured set")
    for field in fields(Gains):
        if field.name == "law":
            gains.add_argument("--law", type=int, choices=(0, 1), help="default: 0")
        else:
            gains.add_argument(
                f"--{field.name.replace('_', '-')}",
                dest=field.name,
                type=float,
                help=f"default: {getattr(defaults, field.name)}",
            )

    parser = argparse.ArgumentParser(
        prog="jbot-track", description="Follow the road from this laptop through the racer."
    )
    parser.add_argument(
        "--racer",
        default=os.environ.get("JBOT_RACER", DEFAULT_RACER),
        help="ws:// URL, HOST or HOST:PORT (default: $JBOT_RACER, else %(default)s)",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    follow = commands.add_parser("follow", parents=[common], help="follow the road, then stop")
    follow.add_argument("--no-undo", action="store_true", help="end the run at the first loss")
    follow.add_argument(
        "--laps", type=int, help="stop after crossing the start line this many times"
    )
    follow.add_argument("--snaps", type=Path, metavar="DIR", help="save every 15th frame's vote")
    follow.add_argument("--log", type=Path, metavar="FILE", help="write every step as JSON")
    mapping = follow.add_mutually_exclusive_group()
    mapping.add_argument(
        "--learn",
        type=Path,
        metavar="FILE",
        help="learn the course from the laps between start-line crossings (use --laps 3 or "
        "more) and write it here",
    )
    mapping.add_argument(
        "--course",
        type=Path,
        metavar="FILE",
        help="drive with a learned course: each segment's boost, brake and base",
    )
    mapping.add_argument(
        "--learn-pace",
        type=Path,
        metavar="FILE",
        help="write pace notes from the last clean lap between crossings (use --laps 2 or more)",
    )
    mapping.add_argument(
        "--pace",
        type=Path,
        metavar="FILE",
        help="drive with pace notes: brake before the bends, boost on the known straights",
    )

    replaying = commands.add_parser(
        "replay", help="render a recorded run as a video: camera, vote and place on the map"
    )
    replaying.add_argument("run", type=Path, help="the run's directory, with log.jsonl")
    replaying.add_argument("--out", type=Path, help="video file (default: RUN.mp4)")
    replaying.add_argument(
        "--every", type=int, default=2, help="keep every Nth frame (default: %(default)s)"
    )

    racing = commands.add_parser(
        "race",
        help="what the racer runs for the phone: wait for the start line, count down, drive "
        "the laps, report RunStatus",
    )
    racing.add_argument("--preset", required=True, help="a preset's name in --presets")
    racing.add_argument(
        "--presets",
        type=Path,
        default=PRESETS_SHIPPED,
        help="presets file (default: presets.json beside this package)",
    )
    racing.add_argument("--laps", type=int, default=1, help="default: %(default)s")
    racing.add_argument("--run", default="phone", help="the run's name, also its record label")
    racing.add_argument("--record", action="store_true", help="record the run on the robot")

    search = commands.add_parser(
        "tune", parents=[common], help="search the gains; the gain options are the start"
    )
    search.add_argument("--rounds", type=int, default=1, help="default: %(default)s")
    search.add_argument(
        "--params",
        nargs="+",
        choices=TUNABLE,
        default=["steer", "slow", "smooth"],
        metavar="GAIN",
        help=f"gains to search, of {', '.join(TUNABLE)} (default: %(default)s)",
    )
    search.add_argument(
        "--out", type=Path, default=Path("tune.json"), help="results (default: %(default)s)"
    )
    return parser
