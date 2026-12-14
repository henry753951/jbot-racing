import asyncio
from collections import deque
from collections.abc import AsyncGenerator, Callable
from types import TracebackType
from typing import Final, Self

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, ConnectionClosedError, WebSocketException

from jbot_racing_wire import (
    ClientMessage,
    Error,
    Frame,
    Hello,
    MapPose,
    Overhead,
    PilotView,
    RunPreset,
    RunStatus,
    State,
    Video,
    WheelCalibration,
    WireError,
    decode_frame,
    decode_overhead,
    decode_racer,
    encode_client,
    is_overhead,
)

CONNECT_TIMEOUT_S: Final = 5.0
_FRAME_BUFFER: Final = 30


class RacerConnectionError(ConnectionError):
    """No connection to the racer: it could not be opened, the racer did not say hello, or the
    connection ended. The message names the URL."""


class RacerError(Exception):
    """The racer refused a request; the message is its reason."""


class RacerClient:
    """One WebSocket connection to the racer.

    Use it as `async with RacerClient(url) as racer:`. Entering connects and waits for the
    racer's Hello; leaving closes the connection, which stops the motors if this client was
    driving.

    Refusals: the protocol has no request ids, and the racer sends an Error only in answer
    to a request, in order. So an Error belongs to something this client sent, and it is
    raised as RacerError by the caller's next call on this client: `send` (after sending its
    own message), `next_state`, or the next step of `frames`. A caller that needs to know
    whether a request was refused sends it and then waits for a State that shows its
    effect; an Error that arrives first is raised from that wait. Nothing is dropped.

    Any call raises RacerConnectionError once the connection has ended.
    """

    def __init__(self, url: str) -> None:
        self.url = url
        self._ws: ClientConnection | None = None
        self._hello: Hello | None = None
        self._state: State | None = None
        self._frames: deque[Frame] = deque(maxlen=_FRAME_BUFFER)
        self._overhead: deque[Frame] = deque(maxlen=_FRAME_BUFFER)
        self._errors: deque[str] = deque()
        self._lost: str | None = None
        self._changed = asyncio.Event()
        self._reader: asyncio.Task[None] | None = None

    async def __aenter__(self) -> Self:
        try:
            # JPEG does not compress, and compressing costs the robot CPU.
            self._ws = await connect(
                self.url, open_timeout=CONNECT_TIMEOUT_S, compression=None, proxy=None
            )
        except (OSError, TimeoutError, WebSocketException) as error:
            raise RacerConnectionError(
                f"cannot connect to the racer at {self.url}: {str(error) or 'timed out'}"
            ) from None
        try:
            self._hello = await self._receive_hello(self._ws)
        except RacerConnectionError:
            await self._ws.close()
            raise
        self._reader = asyncio.create_task(self._read(self._ws))
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        assert self._ws is not None
        assert self._reader is not None
        await self._ws.close()
        await self._reader

    @property
    def hello(self) -> Hello:
        assert self._hello is not None, "use RacerClient in `async with`"
        return self._hello

    @property
    def state(self) -> State | None:
        """The latest State, or None before the first one arrives."""
        return self._state

    async def next_state(self) -> State:
        """The first State that arrives after this call."""
        seen = self._state
        return await self._until(lambda: self._state if self._state is not seen else None)

    async def send(self, message: ClientMessage) -> None:
        """Send `message`, then raise RacerError if the racer refused an earlier request."""
        await self._transmit(message)
        self._raise_refusal()

    async def frames(self) -> AsyncGenerator[Frame]:
        """Camera frames, in order, from the first step on. Video is on while the generator
        runs and goes off when it is closed: iterate it inside `contextlib.aclosing`. One at a
        time per client. A consumer that falls behind by more than 30 frames loses the oldest;
        gaps in `seq` show it."""
        self._frames.clear()
        await self.send(Video(on=True))
        try:
            while True:
                yield await self._until(self._take_frame)
        finally:
            if self._lost is None:
                await self._transmit(Video(on=False))

    async def overhead(self) -> AsyncGenerator[Frame]:
        """Overhead pictures from a phone above the track, as `frames` gives camera frames:
        on while the generator runs, same buffering. `seq` is the racer's count and `t` the
        robot's clock when each arrived."""
        self._overhead.clear()
        await self.send(Overhead(on=True))
        try:
            while True:
                yield await self._until(self._take_overhead)
        finally:
            if self._lost is None:
                await self._transmit(Overhead(on=False))

    async def _receive_hello(self, ws: ClientConnection) -> Hello:
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT_S):
                message = decode_racer(await ws.recv())
        except TimeoutError:
            reason = f"no hello within {CONNECT_TIMEOUT_S:g} s"
        except ConnectionClosed as error:
            reason = f"closed before hello: {error}"
        except WireError as error:
            reason = f"malformed hello: {error}"
        else:
            if isinstance(message, Hello):
                return message
            reason = f"sent {type(message).__name__} before hello"
        raise RacerConnectionError(f"the racer at {self.url} did not say hello: {reason}")

    async def _read(self, ws: ClientConnection) -> None:
        try:
            async for data in ws:
                if isinstance(data, bytes) and is_overhead(data):
                    self._overhead.append(decode_overhead(data))
                elif isinstance(data, bytes):
                    self._frames.append(decode_frame(data))
                else:
                    match decode_racer(data):
                        case State() as state:
                            self._state = state
                        case Error(message):
                            self._errors.append(message)
                        case (
                            Hello()
                            | RunPreset()
                            | RunStatus()
                            | MapPose()
                            | PilotView()
                            | WheelCalibration()
                        ):
                            # A pilot reads its own run; this client keeps the state.
                            pass
                self._wake()
            self._lost = f"the connection to the racer at {self.url} is closed"
        except ConnectionClosedError as error:
            self._lost = f"lost the connection to the racer at {self.url}: {error}"
        except WireError as error:
            self._lost = f"the racer at {self.url} sent a malformed message: {error}"
            await ws.close()
        self._wake()

    async def _transmit(self, message: ClientMessage) -> None:
        assert self._ws is not None, "use RacerClient in `async with`"
        if self._lost is not None:
            raise RacerConnectionError(self._lost)
        try:
            await self._ws.send(encode_client(message))
        except ConnectionClosed as error:
            raise RacerConnectionError(
                f"lost the connection to the racer at {self.url}: {error}"
            ) from None

    async def _until[T](self, take: Callable[[], T | None]) -> T:
        while True:
            self._raise_refusal()
            value = take()
            if value is not None:
                return value
            if self._lost is not None:
                raise RacerConnectionError(self._lost)
            await self._changed.wait()

    def _raise_refusal(self) -> None:
        if self._errors:
            raise RacerError(self._errors.popleft())

    def _take_frame(self) -> Frame | None:
        return self._frames.popleft() if self._frames else None

    def _take_overhead(self) -> Frame | None:
        return self._overhead.popleft() if self._overhead else None

    def _wake(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()
