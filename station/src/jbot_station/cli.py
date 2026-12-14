import argparse
import asyncio
import os
import shutil
import subprocess
import sys
from collections.abc import Awaitable, Callable, Sequence
from contextlib import aclosing
from dataclasses import fields
from datetime import datetime
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

from jbot_racing_wire import (
    DEFAULT_PORT,
    LOG_NAME,
    WS_PATH,
    Drive,
    Estop,
    Frame,
    FrameRecord,
    Record,
    SetMaxDuty,
    State,
    WireError,
    read_run,
)
from jbot_station.client import RacerClient, RacerConnectionError, RacerError

DEFAULT_RACER: Final = f"ws://localhost:{DEFAULT_PORT}{WS_PATH}"
DRIVE_PERIOD_S: Final = 0.05
MAX_DRIVE_S: Final = 10.0
SNAP_TIMEOUT_S: Final = 5.0
CONFIRM_TIMEOUT_S: Final = 2.0
REMOTE_RUNS: Final = "jbot-racing/racer/var/runs/"
# The repository's git-ignored data/runs; this file is station/src/jbot_station/cli.py.
DEFAULT_RUNS_DIR: Final = Path(__file__).resolve().parents[3] / "data" / "runs"

_STOP: Final = Drive(0.0, 0.0)
_ESTOPPED: Final = "the e-stop is engaged; release it with `jbot-station estop --release`"

type Action = Callable[[RacerClient, argparse.Namespace], Awaitable[None]]


class CommandError(Exception):
    """A command could not do what was asked; the message says why in one line."""


def racer_url(text: str) -> str:
    """The racer's WebSocket URL: a ws:// or wss:// URL as given, a bare `HOST` or `HOST:PORT`
    expanded to `ws://HOST:PORT/ws` with the default port. Raises ValueError otherwise."""
    if "://" in text:
        if urlsplit(text).scheme not in ("ws", "wss"):
            raise ValueError(f"not a ws:// or wss:// URL: {text}")
        return text
    host, _, port = text.partition(":")
    if not host or (port and not port.isdigit()):
        raise ValueError(f"not HOST, HOST:PORT or a ws:// URL: {text}")
    return f"ws://{host}:{port or DEFAULT_PORT}{WS_PATH}"


def describe_runs(runs_dir: Path) -> list[str]:
    """One line per run in `runs_dir`, by name: its frame count, or why it cannot be read."""
    lines: list[str] = []
    for run_dir in sorted(path for path in runs_dir.iterdir() if (path / LOG_NAME).is_file()):
        try:
            frames = sum(isinstance(record, FrameRecord) for record in read_run(run_dir))
        except WireError as error:
            lines.append(f"{run_dir.name}: unreadable: {error}")
        else:
            lines.append(f"{run_dir.name}: {frames} frames")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "pull":
            _pull(args.host, args.dest)
        else:
            try:
                url = racer_url(args.racer)
            except ValueError as error:
                parser.error(f"--racer: {error}")
            asyncio.run(_on_racer(url, args.action, args))
    except (CommandError, RacerError, RacerConnectionError) as error:
        print(f"jbot-station: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("jbot-station: interrupted", file=sys.stderr)
        return 130
    return 0


async def _on_racer(url: str, action: Action, args: argparse.Namespace) -> None:
    async with RacerClient(url) as racer:
        await action(racer, args)


async def _status(racer: RacerClient, args: argparse.Namespace) -> None:
    state = await _state_where(racer, lambda _: True, "the racer sent no state")
    for prefix, record in (("hello", racer.hello), ("state", state)):
        for field in fields(record):
            print(f"{prefix}.{field.name}: {_text(getattr(record, field.name))}")


async def _snap(racer: RacerClient, args: argparse.Namespace) -> None:
    out: Path = args.out or Path("snaps") / f"{datetime.now():%Y%m%d-%H%M%S}.jpg"
    frame = await (_fresh_overhead(racer) if args.overhead else _fresh_frame(racer))
    await asyncio.to_thread(_save, out, frame.jpeg)
    print(out)


async def _fresh_overhead(racer: RacerClient) -> Frame:
    try:
        async with asyncio.timeout(SNAP_TIMEOUT_S), aclosing(racer.overhead()) as pictures:
            return await anext(pictures)
    except TimeoutError:
        raise CommandError(
            f"no overhead picture within {SNAP_TIMEOUT_S:g} s: is a phone sending them?"
        ) from None


def _save(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


async def _fresh_frame(racer: RacerClient) -> Frame:
    # The first frame after video goes on may have waited in a buffer on the robot.
    try:
        async with asyncio.timeout(SNAP_TIMEOUT_S), aclosing(racer.frames()) as frames:
            await anext(frames)
            return await anext(frames)
    except TimeoutError:
        raise CommandError(
            f"the camera delivers nothing: no frame within {SNAP_TIMEOUT_S:g} s"
        ) from None


async def _drive(racer: RacerClient, args: argparse.Namespace) -> None:
    command = Drive(args.left, args.right)
    seen = await _state_where(racer, lambda _: True, "the racer sent no state")
    if seen.estopped:
        raise CommandError(_ESTOPPED)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + args.seconds
    tick = loop.time()
    fresh_states = 0
    try:
        while tick < deadline:
            await racer.send(command)
            state = racer.state
            if state is not None and state is not seen:
                seen = state
                fresh_states += 1
                if state.estopped:
                    raise CommandError(_ESTOPPED)
                # The first State after the first Drive may have left the robot before it.
                if fresh_states == 2:
                    print(
                        f"applied: left {_text(state.left)}, right {_text(state.right)}"
                        f" (max_duty {_text(state.max_duty)})"
                    )
            tick += DRIVE_PERIOD_S
            await asyncio.sleep(max(0.0, min(tick, deadline) - loop.time()))
    finally:
        await racer.send(_STOP)


async def _stop(racer: RacerClient, args: argparse.Namespace) -> None:
    await racer.send(_STOP)
    await _state_where(
        racer,
        lambda state: state.left == 0 and state.right == 0,
        "the racer did not report the motors stopped",
    )
    print("stopped")


async def _estop(racer: RacerClient, args: argparse.Namespace) -> None:
    engaged = not args.release
    await racer.send(Estop(engaged))
    await _state_where(
        racer,
        lambda state: state.estopped == engaged,
        f"the racer did not report the e-stop {'engaged' if engaged else 'released'}",
    )
    print(f"estopped: {_text(engaged)}")


async def _max_duty(racer: RacerClient, args: argparse.Namespace) -> None:
    await racer.send(SetMaxDuty(args.value))
    state = await _state_where(
        racer,
        lambda state: state.max_duty == args.value,
        f"the racer did not apply max_duty {_text(args.value)}",
    )
    print(f"max_duty: {_text(state.max_duty)}")


async def _record_start(racer: RacerClient, args: argparse.Namespace) -> None:
    before = (await _state_where(racer, lambda _: True, "the racer sent no state")).recording
    await racer.send(Record(on=True, label=args.label))
    state = await _state_where(
        racer,
        lambda state: state.recording not in (None, before),
        "the racer did not start recording",
    )
    print(state.recording)


async def _record_stop(racer: RacerClient, args: argparse.Namespace) -> None:
    before = await _state_where(racer, lambda _: True, "the racer sent no state")
    if before.recording is None:
        raise CommandError("not recording")
    await racer.send(Record(on=False, label=""))
    state = await _state_where(
        racer, lambda state: state.recording is None, "the racer did not stop recording"
    )
    # Whether the count outlives the run is the racer's choice; the last one seen while
    # recording is a lower bound either way.
    print(max(state.recorded_frames, before.recorded_frames))


async def _state_where(racer: RacerClient, ok: Callable[[State], bool], failure: str) -> State:
    """The first State from now on that satisfies `ok`; CommandError(`failure`) after
    CONFIRM_TIMEOUT_S without one."""
    try:
        async with asyncio.timeout(CONFIRM_TIMEOUT_S):
            while True:
                state = await racer.next_state()
                if ok(state):
                    return state
    except TimeoutError:
        raise CommandError(f"{failure} within {CONFIRM_TIMEOUT_S:g} s") from None


def _pull(host: str, dest: Path) -> None:
    rsync = shutil.which("rsync")
    if rsync is None:
        raise CommandError("rsync is not installed")
    dest.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([rsync, "-az", f"{host}:{REMOTE_RUNS}", f"{dest}/"], check=False)
    if result.returncode != 0:
        raise CommandError(f"rsync from {host} exited with status {result.returncode}")
    print("\n".join(describe_runs(dest)) or f"no runs in {dest}")


def _text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "none"
    return str(value)


def _duty(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}") from None
    if not -1.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError(f"duty must be in [-1, 1], got {text}")
    return value


def _seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}") from None
    if not 0.0 < value <= MAX_DRIVE_S:
        raise argparse.ArgumentTypeError(f"must be in (0, {MAX_DRIVE_S:g}], got {text}")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jbot-station", description="Talk to the racer on the JetBot."
    )
    parser.add_argument(
        "--racer",
        default=os.environ.get("JBOT_RACER", DEFAULT_RACER),
        help="ws:// URL, HOST or HOST:PORT (default: $JBOT_RACER, else %(default)s)",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    commands.add_parser("status", help="print the hello and one state").set_defaults(action=_status)

    snap = commands.add_parser("snap", help="save one fresh camera frame as JPEG")
    snap.add_argument("--out", type=Path, help="default: snaps/YYYYMMDD-HHMMSS.jpg")
    snap.add_argument(
        "--overhead", action="store_true", help="the phone's view from above, not the robot's"
    )
    snap.set_defaults(action=_snap)

    drive = commands.add_parser("drive", help="drive both wheels for a while, then stop")
    drive.add_argument("left", type=_duty, metavar="LEFT", help="duty in [-1, 1]")
    drive.add_argument("right", type=_duty, metavar="RIGHT", help="duty in [-1, 1]")
    drive.add_argument(
        "--seconds", type=_seconds, default=1.0, help=f"at most {MAX_DRIVE_S:g} (default: 1)"
    )
    drive.set_defaults(action=_drive)

    commands.add_parser("stop", help="stop the motors").set_defaults(action=_stop)

    estop = commands.add_parser("estop", help="engage the e-stop latch")
    estop.add_argument("--release", action="store_true", help="release it instead")
    estop.set_defaults(action=_estop)

    max_duty = commands.add_parser("max-duty", help="set the duty limit")
    max_duty.add_argument("value", type=float, metavar="VALUE", help="in (0, 1]")
    max_duty.set_defaults(action=_max_duty)

    record = commands.add_parser("record", help="record a run on the robot")
    record_commands = record.add_subparsers(dest="record", required=True, metavar="start|stop")
    start = record_commands.add_parser("start", help="start a run; prints its name")
    start.add_argument("label", metavar="LABEL")
    start.set_defaults(action=_record_start)
    record_commands.add_parser("stop", help="stop the run; prints its frame count").set_defaults(
        action=_record_stop
    )

    pull = commands.add_parser("pull", help="rsync recorded runs from the robot and list them")
    pull.add_argument("host", metavar="USER@HOST")
    pull.add_argument(
        "--dest", type=Path, default=DEFAULT_RUNS_DIR, help="default: the repository's data/runs"
    )
    return parser
