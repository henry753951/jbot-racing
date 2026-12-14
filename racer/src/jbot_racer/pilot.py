"""The onboard pilot as a child process: `StartRun` starts it, one at a time.

The pilot is a client of the racer like any other: it connects back over the wire, drives
with `Drive` and reports with `RunStatus`. So every safety rule stays in the racer, and a
pilot that hangs or crashes is stopped by the command timeout like a lost laptop.
"""

import asyncio
import json
import logging
import signal
from collections import deque
from collections.abc import Sequence
from pathlib import Path
from typing import Final, cast

from jbot_racing_wire import RunPreset

log = logging.getLogger(__name__)

STOP_GRACE_S: Final = 5.0
"""How long a pilot has after SIGTERM to stop the motors and exit before it is killed."""
_STDERR_LINES: Final = 20


class PilotError(Exception):
    """A run that cannot start; the message says why in one line."""


class PilotLauncher:
    """Runs `command` plus the run's options as the pilot. `presets_file` is a JSON list of
    objects with at least `name`, `mode` and `description`; it is read on every call, so an
    edit on the robot shows at the next connection."""

    def __init__(self, command: Sequence[str], presets_file: Path) -> None:
        self._command = list(command)
        self._presets_file = presets_file
        self._process: asyncio.subprocess.Process | None = None
        self._stderr: deque[str] = deque(maxlen=_STDERR_LINES)
        self._readers: list[asyncio.Task[None]] = []

    def presets(self) -> list[RunPreset]:
        """The presets on offer; none when the file is missing or malformed (logged)."""
        try:
            raw: object = json.loads(self._presets_file.read_text())
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            log.warning("presets in %s: %s", self._presets_file, error)
            return []
        if not isinstance(raw, list):
            log.warning("presets in %s: not a list", self._presets_file)
            return []
        presets: list[RunPreset] = []
        for entry in cast(list[object], raw):
            if not isinstance(entry, dict):
                continue
            item = cast(dict[str, object], entry)
            name, mode, description = item.get("name"), item.get("mode"), item.get("description")
            if isinstance(name, str) and isinstance(mode, str) and isinstance(description, str):
                presets.append(RunPreset(name, mode, description))
        return presets

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def start(self, url: str, run: str, preset: str, laps: int, record: bool) -> None:
        """Start the pilot for `run` against the racer at `url`. Raises PilotError while one
        is running, for an unknown preset, fewer than one lap, or a pilot that cannot be
        started."""
        if self.running:
            raise PilotError("a run is already going; stop it first")
        if laps < 1:
            raise PilotError("laps must be at least 1")
        if preset not in {p.name for p in self.presets()}:
            raise PilotError(f"no preset {preset!r} on the robot")
        options = ["--racer", url, "race", "--preset", preset, "--laps", str(laps), "--run", run]
        if record:
            options.append("--record")
        self._stderr.clear()
        try:
            self._process = await asyncio.create_subprocess_exec(
                *self._command,
                *options,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as error:
            raise PilotError(f"cannot start the pilot: {error}") from None
        assert self._process.stdout is not None
        assert self._process.stderr is not None
        self._readers = [
            asyncio.create_task(self._log_lines(self._process.stdout, None)),
            asyncio.create_task(self._log_lines(self._process.stderr, self._stderr)),
        ]
        log.info("pilot started for run %s: %s laps of %s", run, laps, preset)

    async def wait(self) -> tuple[int, str]:
        """Wait for the running pilot to exit: its exit code and the last line it wrote to
        stderr, or "" when it wrote none."""
        assert self._process is not None
        code = await self._process.wait()
        await asyncio.gather(*self._readers, return_exceptions=True)
        last = next((line for line in reversed(self._stderr) if line.strip()), "")
        return code, last

    async def stop(self) -> None:
        """Stop the running pilot, if any: SIGTERM, then SIGKILL after `STOP_GRACE_S`."""
        process = self._process
        if process is None or process.returncode is not None:
            return
        process.send_signal(signal.SIGTERM)
        try:
            async with asyncio.timeout(STOP_GRACE_S):
                await process.wait()
        except TimeoutError:
            log.warning("pilot ignored SIGTERM; killing it")
            process.kill()
            await process.wait()

    async def _log_lines(self, stream: asyncio.StreamReader, keep: deque[str] | None) -> None:
        async for raw in stream:
            line = raw.decode(errors="replace").rstrip()
            log.info("pilot: %s", line)
            if keep is not None:
                keep.append(line)
