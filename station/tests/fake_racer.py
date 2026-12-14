import asyncio
import contextlib
import itertools
import threading
import time
from dataclasses import dataclass

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from jbot_racing_wire import (
    WS_PATH,
    ClientMessage,
    Drive,
    Error,
    Estop,
    Frame,
    Hello,
    Overhead,
    Record,
    SetMaxDuty,
    State,
    Video,
    decode_client,
    encode_frame,
    encode_overhead,
    encode_racer,
)

RUN_PREFIX = "20261215-101500-"


@dataclass
class _Client:
    ws: ServerConnection
    video: bool = False
    overhead: bool = False


class FakeRacer:
    """A racer on a loopback port, in its own thread so sync CLI tests can call `main`.

    It speaks the wire protocol the way the real one is specified to: Hello on connect, State
    at 10 Hz, 30 fps frames after Video(on=True), 10 Hz overhead pictures after
    Overhead(on=True), Error for a refused request, Drive clamped to max_duty, ignored while
    e-stopped, and zeroed after the command timeout or when the driving connection closes.
    """

    hello = Hello(
        name="fake", camera_width=320, camera_height=240, camera_fps=30, command_timeout_s=0.5
    )

    def __init__(self) -> None:
        self.port = 0
        self.received: list[ClientMessage] = []
        self.drives: list[tuple[float, Drive]] = []
        self.sent_frames: list[bytes] = []
        self.sent_overhead: list[bytes] = []
        self.left = 0.0
        self.right = 0.0
        self.estopped = False
        self.max_duty = 0.25
        self.recording: str | None = None
        self.recorded_frames = 0
        self._seq = 0
        self._last_drive = 0.0
        self._driver: ServerConnection | None = None
        self._ready = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}{WS_PATH}"

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        async with serve(self._handle, "127.0.0.1", 0) as server:
            self.port = next(iter(server.sockets)).getsockname()[1]
            self._ready.set()
            await self._stop.wait()

    def wait_ready(self) -> None:
        assert self._ready.wait(5)

    def shut_down(self) -> None:
        assert self._loop is not None
        assert self._stop is not None
        self._loop.call_soon_threadsafe(self._stop.set)

    async def _handle(self, ws: ServerConnection) -> None:
        client = _Client(ws)
        await ws.send(encode_racer(self.hello))
        stream = asyncio.create_task(self._stream(client))
        try:
            with contextlib.suppress(ConnectionClosed):
                async for text in ws:
                    message = decode_client(text)
                    self.received.append(message)
                    refusal = self._apply(client, message)
                    if refusal is not None:
                        await ws.send(encode_racer(Error(refusal)))
        finally:
            stream.cancel()
            if self._driver is ws:
                self.left = self.right = 0.0

    def _apply(self, client: _Client, message: ClientMessage) -> str | None:
        match message:
            case Drive(left, right):
                self.drives.append((time.monotonic(), message))
                self._driver = client.ws
                self._last_drive = time.monotonic()
                if not self.estopped:
                    self.left = max(-self.max_duty, min(self.max_duty, left))
                    self.right = max(-self.max_duty, min(self.max_duty, right))
            case Estop(engaged):
                self.estopped = engaged
                if engaged:
                    self.left = self.right = 0.0
            case SetMaxDuty(max_duty):
                if not 0 < max_duty <= 1:
                    return "max_duty must be in (0, 1]"
                self.max_duty = max_duty
            case Record(on=True, label=label):
                if self.recording is not None:
                    return f"already recording {self.recording}"
                self.recording = RUN_PREFIX + label
                self.recorded_frames = 0
            case Record(on=False):
                self.recording = None
            case Video(on):
                client.video = on
            case Overhead(on):
                client.overhead = on
        return None

    async def _stream(self, client: _Client) -> None:
        with contextlib.suppress(ConnectionClosed):
            for tick in itertools.count(1):
                await asyncio.sleep(1 / 30)
                if client.video:
                    self._seq += 1
                    jpeg = b"\xff\xd8" + f"frame {self._seq}".encode() + b"\xff\xd9"
                    self.sent_frames.append(jpeg)
                    await client.ws.send(encode_frame(Frame(self._seq, time.time(), jpeg)))
                if tick % 3 == 0:
                    await client.ws.send(encode_racer(self._state()))
                    if client.overhead:
                        seq = len(self.sent_overhead)
                        jpeg = b"\xff\xd8" + f"above {seq}".encode() + b"\xff\xd9"
                        self.sent_overhead.append(jpeg)
                        await client.ws.send(encode_overhead(Frame(seq, time.time(), jpeg)))

    def _state(self) -> State:
        if time.monotonic() - self._last_drive > self.hello.command_timeout_s:
            self.left = self.right = 0.0
        if self.recording is not None:
            self.recorded_frames += 1
        return State(
            t=time.time(),
            left=self.left,
            right=self.right,
            estopped=self.estopped,
            max_duty=self.max_duty,
            recording=self.recording,
            recorded_frames=self.recorded_frames,
            camera_fps=30.0,
        )
