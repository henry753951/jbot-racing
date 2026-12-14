import asyncio
import os
import signal
import time
from collections import deque
from dataclasses import dataclass
from typing import Final

from jbot_racer.hardware.camera import CameraError
from jbot_racing_wire import Frame

_BOUNDARY: Final = b"--frame\r\n"
_HEADER_END: Final = b"\r\n\r\n"
_MAX_HEADER: Final = 1024
_READ_SIZE: Final = 64 * 1024
_LOG_KEPT: Final = 4096
_EXIT_GRACE_S: Final = 2.0


class MultipartParser:
    """Splits the `multipartmux boundary=frame` byte stream into its parts' bodies.

    Bytes outside a part are skipped, so stray output resynchronises at the next boundary
    instead of ending the stream.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._length: int | None = None

    def feed(self, chunk: bytes) -> list[bytes]:
        """The bodies of every part `chunk` completes, in stream order."""
        self._buffer += chunk
        bodies: list[bytes] = []
        while True:
            if self._length is None:
                self._length = self._take_header()
                if self._length is None:
                    return bodies
            if len(self._buffer) < self._length:
                return bodies
            bodies.append(bytes(self._buffer[: self._length]))
            del self._buffer[: self._length]
            self._length = None

    def _take_header(self) -> int | None:
        while True:
            start = self._buffer.find(_BOUNDARY)
            if start < 0:
                del self._buffer[: max(0, len(self._buffer) - len(_BOUNDARY) + 1)]
                return None
            del self._buffer[:start]
            end = self._buffer.find(_HEADER_END, 0, _MAX_HEADER)
            if end < 0:
                if len(self._buffer) < _MAX_HEADER:
                    return None
                del self._buffer[: len(_BOUNDARY)]
                continue
            header = bytes(self._buffer[len(_BOUNDARY) : end])
            del self._buffer[: end + len(_HEADER_END)]
            length = _content_length(header)
            if length is not None:
                return length


def _content_length(header: bytes) -> int | None:
    for line in header.split(b"\r\n"):
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"content-length" and value.strip().isdigit():
            return int(value)
    return None


@dataclass(frozen=True)
class GstCameraSettings:
    """`flip_method` is nvvidconv's (0 none, 2 rotate 180).

    The sensor is read as jetbot 0.4.3's `Camera` reads it: sensor mode 3 (full field of
    view, 4:3) at 816x616. The camera intrinsics and tint profile calibrated through that
    library hold only for this capture and a 4:3 output size.
    """

    sensor_id: int
    width: int
    height: int
    fps: int
    flip_method: int
    jpeg_quality: int


def gst_launch_command(settings: GstCameraSettings, frames_fd: int) -> list[str]:
    """The child's command line; the multipart JPEG stream goes to `frames_fd`."""
    s = settings
    pipeline = (
        f"nvarguscamerasrc sensor-id={s.sensor_id} sensor-mode=3 "
        f"! video/x-raw(memory:NVMM),width=816,height=616,format=NV12,framerate={s.fps}/1 "
        f"! nvvidconv flip-method={s.flip_method} "
        f"! video/x-raw,width={s.width},height={s.height},format=I420 "
        f"! jpegenc quality={s.jpeg_quality} "
        f"! multipartmux boundary=frame ! fdsink fd={frames_fd}"
    )
    return ["gst-launch-1.0", "-q", *pipeline.split()]


class GstCamera:
    """The JetBot's CSI camera through a `gst-launch-1.0` child that encodes JPEG on the Jetson.

    No OpenCV or GObject bindings: neither has a GStreamer-enabled wheel for the robot. Frames
    come on a pipe of their own, because nvarguscamerasrc prints to stdout and a line landing
    inside a JPEG would corrupt it; stdout and stderr are kept as the child's log.
    """

    def __init__(
        self,
        settings: GstCameraSettings,
        process: asyncio.subprocess.Process,
        frames: asyncio.StreamReader,
        frames_transport: asyncio.ReadTransport,
    ) -> None:
        self._settings = settings
        self._process = process
        self._frames = frames
        self._frames_transport = frames_transport
        self._parser = MultipartParser()
        self._ready: deque[tuple[float, bytes]] = deque()
        self._seq = 0
        self._log = bytearray()
        self._log_drained = asyncio.create_task(self._drain_log())

    @property
    def width(self) -> int:
        return self._settings.width

    @property
    def height(self) -> int:
        return self._settings.height

    @property
    def fps(self) -> int:
        return self._settings.fps

    async def read(self) -> Frame:
        while not self._ready:
            chunk = await self._frames.read(_READ_SIZE)
            if not chunk:
                raise CameraError(await self._exit_reason())
            received = time.time()
            self._ready.extend((received, jpeg) for jpeg in self._parser.feed(chunk))
        # A caller slower than the camera would otherwise work through a backlog as deep as
        # the pipe, every frame about 0.1 s old: the pilot steers on the newest.
        while len(self._ready) > 1:
            self._ready.popleft()
            self._seq += 1
        received, jpeg = self._ready.popleft()
        self._seq += 1
        return Frame(self._seq, received, jpeg)

    async def close(self) -> None:
        if self._process.returncode is None:
            # SIGINT lets gst-launch take the pipeline down cleanly; a killed nvarguscamerasrc
            # can leave nvargus-daemon holding the sensor until it is restarted.
            self._process.send_signal(signal.SIGINT)
            try:
                await asyncio.wait_for(self._process.wait(), _EXIT_GRACE_S)
            except TimeoutError:
                self._process.kill()
                await self._process.wait()
        await self._log_drained
        self._frames_transport.close()

    async def _drain_log(self) -> None:
        output = self._process.stdout
        assert output is not None
        while chunk := await output.read(_READ_SIZE):
            self._log += chunk
            del self._log[:-_LOG_KEPT]

    async def _exit_reason(self) -> str:
        code = await self._process.wait()
        await self._log_drained
        output = self._log.decode(errors="replace").strip() or "(no output)"
        return f"gst-launch-1.0 exited with status {code}:\n{output}"


async def open_gst_camera(settings: GstCameraSettings) -> GstCamera:
    """Start the pipeline. Raises CameraError if gst-launch-1.0 is not installed; a pipeline that
    fails later (camera busy, no sensor) raises CameraError from `read`."""
    read_fd, write_fd = os.pipe()
    try:
        process = await asyncio.create_subprocess_exec(
            *gst_launch_command(settings, write_fd),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            pass_fds=(write_fd,),
            # Out of the terminal's process group: Ctrl+C stops the racer, which then closes
            # the camera, instead of killing the pipeline first and reporting a camera failure.
            start_new_session=True,
        )
    except FileNotFoundError as error:
        os.close(read_fd)
        raise CameraError(f"gst-launch-1.0 not found ({error}); this needs the JetBot") from None
    finally:
        # Only the child writes frames; with our copy closed, its exit ends the stream.
        os.close(write_fd)
    frames = asyncio.StreamReader()
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(frames), os.fdopen(read_fd, "rb", buffering=0)
    )
    return GstCamera(settings, process, frames, transport)
