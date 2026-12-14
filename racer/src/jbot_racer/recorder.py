import asyncio
import logging
import queue
import re
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from jbot_racing_wire import (
    FRAMES_DIR,
    LOG_NAME,
    OVERHEAD_DIR,
    DriveRecord,
    Frame,
    FrameRecord,
    OverheadRecord,
    PhoneRecord,
    RunMeta,
    RunRecord,
    encode_record,
    frame_file,
    overhead_file,
)

log = logging.getLogger(__name__)

LABEL_PATTERN: Final = re.compile(r"[a-z0-9_-]{1,40}")


@dataclass(frozen=True, slots=True)
class _Overhead:
    record: OverheadRecord
    jpeg: bytes


type _Job = RunRecord | Frame | _Overhead | None


class RecordingError(Exception):
    """A refused start or stop, or a run that could not be written."""


class _RunWriter:
    """Writes one run directory on its own thread, in the order the jobs were queued, so the
    event loop never waits for the SD card. `None` ends the run."""

    def __init__(self, run_dir: Path) -> None:
        self._run_dir = run_dir
        self._jobs: queue.SimpleQueue[_Job] = queue.SimpleQueue()
        self.created: Future[None] = Future()
        self.error: OSError | None = None
        # A daemon, so a run nobody stopped cannot keep the process alive; read_run tolerates
        # the truncated last line that can leave.
        self._thread = threading.Thread(target=self._work, name=f"run {run_dir.name}", daemon=True)
        self._thread.start()

    def put(self, job: _Job) -> None:
        if self.error is None:
            self._jobs.put(job)

    async def finish(self) -> None:
        """Write what is queued, close the log and wait for the thread. Raises the OSError
        that stopped the writer, if one did."""
        self._jobs.put(None)
        await asyncio.to_thread(self._thread.join)
        if self.error is not None:
            raise self.error

    def _work(self) -> None:
        try:
            (self._run_dir / FRAMES_DIR).mkdir(parents=True)
            (self._run_dir / OVERHEAD_DIR).mkdir()
        except OSError as error:
            self.created.set_exception(error)
            return
        self.created.set_result(None)
        try:
            with (self._run_dir / LOG_NAME).open("w") as run_log:
                while (job := self._jobs.get()) is not None:
                    if isinstance(job, Frame):
                        file = frame_file(job.seq)
                        (self._run_dir / file).write_bytes(job.jpeg)
                        run_log.write(encode_record(FrameRecord(job.seq, job.t, file)) + "\n")
                    elif isinstance(job, _Overhead):
                        (self._run_dir / job.record.file).write_bytes(job.jpeg)
                        run_log.write(encode_record(job.record) + "\n")
                    else:
                        run_log.write(encode_record(job) + "\n")
                    if self._jobs.empty():
                        run_log.flush()
        except OSError as error:
            log.error("recording %s failed: %s", self._run_dir.name, error)
            self.error = error


@dataclass
class _Run:
    name: str
    writer: _RunWriter
    frames: int = 0


class Recorder:
    """Records runs in the `jbot_racing_wire.runlog` format under `runs_dir`, one at a time."""

    def __init__(
        self, runs_dir: Path, *, camera_width: int, camera_height: int, camera_fps: int
    ) -> None:
        self._runs_dir = runs_dir
        self._camera = (camera_width, camera_height, camera_fps)
        self._run: _Run | None = None

    @property
    def name(self) -> str | None:
        """The current run's name, None when not recording."""
        return None if self._run is None else self._run.name

    @property
    def frames(self) -> int:
        """Frames recorded in the current run, 0 when not recording."""
        return 0 if self._run is None else self._run.frames

    async def start(self, label: str, duty: tuple[float, float]) -> str:
        """Start a run named `YYYYMMDD-HHMMSS-<label>` whose duty is `duty` (left, right) until
        the next `add_drive`, and return its name. Raises RecordingError for a label outside
        LABEL_PATTERN, while recording, or if the run directory cannot be created."""
        if self._run is not None:
            raise RecordingError(f"already recording {self._run.name}")
        if not LABEL_PATTERN.fullmatch(label):
            raise RecordingError(f"label {label!r} must match {LABEL_PATTERN.pattern}")
        started = time.time()
        name = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(started))}-{label}"
        run = _Run(name, _RunWriter(self._runs_dir / name))
        self._run = run
        width, height, fps = self._camera
        run.writer.put(RunMeta(name, label, started, width, height, fps))
        run.writer.put(DriveRecord(started, *duty))
        try:
            await asyncio.wrap_future(run.writer.created)
        except OSError as error:
            if self._run is run:
                self._run = None
            raise RecordingError(f"cannot create run {name}: {error}") from None
        return name

    def add_frame(self, frame: Frame) -> None:
        """Record `frame` if recording. Its JPEG is written unmodified."""
        if self._run is not None:
            self._run.writer.put(frame)
            self._run.frames += 1

    def add_overhead(self, picture: Frame, phone_t: float) -> None:
        """Record an overhead picture, if recording: `picture` carries the racer's `seq` and
        the robot's arrival time, `phone_t` the phone's time it was taken."""
        if self._run is not None:
            record = OverheadRecord(picture.t, phone_t, picture.seq, overhead_file(picture.seq))
            self._run.writer.put(_Overhead(record, picture.jpeg))

    def add_drive(self, left: float, right: float) -> None:
        """Record that the applied duty changed now, if recording."""
        if self._run is not None:
            self._run.writer.put(DriveRecord(time.time(), left, right))

    def add_phone(self, record: PhoneRecord) -> None:
        """Record a phone sample, if recording."""
        if self._run is not None:
            self._run.writer.put(record)

    async def stop(self) -> str:
        """End the run once everything queued is on disk and return its name. Raises
        RecordingError when not recording or when writing the run failed."""
        run = self._run
        if run is None:
            raise RecordingError("not recording")
        self._run = None
        try:
            await run.writer.finish()
        except OSError as error:
            raise RecordingError(f"run {run.name} is incomplete: {error}") from None
        return run.name
