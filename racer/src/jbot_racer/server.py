import asyncio
import logging
import time
from collections import deque
from types import TracebackType
from typing import Final, Self
from urllib.parse import urlsplit

from websockets.asyncio.server import Server, ServerConnection, broadcast, serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from jbot_racer.drive import DriveController, EstopEngagedError
from jbot_racer.hardware import Camera
from jbot_racer.recorder import Recorder, RecordingError
from jbot_racer.static import StaticFiles
from jbot_racing_wire import (
    WS_PATH,
    ClientMessage,
    Drive,
    Error,
    Estop,
    Frame,
    Hello,
    Imu,
    ManualDrive,
    Marker,
    Pose,
    Record,
    SetMaxDuty,
    State,
    Video,
    decode_client,
    encode_frame,
    encode_racer,
    phone_record,
)

log = logging.getLogger(__name__)

STATE_INTERVAL_S: Final = 0.1
_FPS_WINDOW_S: Final = 1.0


class _Client:
    """One connection. Holds at most the newest frame it has not been sent yet, so a slow
    client drops frames instead of queueing them."""

    def __init__(self, connection: ServerConnection) -> None:
        self.connection = connection
        self.video = False
        self._frame: Frame | None = None
        self._frame_ready = asyncio.Event()

    def offer(self, frame: Frame) -> None:
        if self.video:
            self._frame = frame
            self._frame_ready.set()

    async def send_video(self) -> None:
        while True:
            await self._frame_ready.wait()
            self._frame_ready.clear()
            frame, self._frame = self._frame, None
            if frame is not None and self.video:
                try:
                    await self.connection.send(encode_frame(frame))
                except ConnectionClosed:
                    return


class RacerServer:
    """The racer on one port: the wire protocol at WS_PATH, the dashboard's files elsewhere.

    Reads the camera from entering until exit, which also stops the motors and any recording.
    Does not close the camera or the drive; their owner does.
    """

    def __init__(
        self,
        *,
        name: str,
        camera: Camera,
        drive: DriveController,
        recorder: Recorder,
        dashboard: StaticFiles,
        host: str,
        port: int,
    ) -> None:
        self._name = name
        self._camera = camera
        self._drive = drive
        self._recorder = recorder
        self._host = host
        self._port = port
        self._dashboard = dashboard
        self._clients: set[_Client] = set()
        self._driver: _Client | None = None
        self._frame_times: deque[float] = deque()
        self._server: Server | None = None
        self._tasks: list[asyncio.Task[None]] = []

    @property
    def port(self) -> int:
        """The port listened on, which the OS picked if 0 was asked for."""
        assert self._server is not None
        return self._server.sockets[0].getsockname()[1]

    async def __aenter__(self) -> Self:
        self._server = await serve(
            self._handle, self._host, self._port, process_request=self._route
        )
        self._tasks = [
            asyncio.create_task(self._read_camera()),
            asyncio.create_task(self._send_state()),
        ]
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        assert self._server is not None
        try:
            self._drive.stop()
        finally:
            self._server.close()
            for task in self._tasks:
                task.cancel()
            await asyncio.gather(*self._tasks, return_exceptions=True)
            await self._server.wait_closed()
            if self._recorder.name is not None:
                await self._recorder.stop()

    async def wait(self) -> None:
        """Serve until cancelled. Raises CameraError when the camera fails."""
        done, _ = await asyncio.wait(self._tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()

    async def _route(self, connection: ServerConnection, request: Request) -> Response | None:
        path = urlsplit(request.path).path
        if path == WS_PATH:
            return None
        file = await self._dashboard.get(path)
        headers = Headers([*file.headers, ("Content-Length", str(len(file.body)))])
        return Response(file.status, file.status.phrase, headers, file.body)

    async def _handle(self, connection: ServerConnection) -> None:
        client = _Client(connection)
        self._clients.add(client)
        sending_video = asyncio.create_task(client.send_video())
        try:
            await connection.send(
                encode_racer(
                    Hello(
                        self._name,
                        self._camera.width,
                        self._camera.height,
                        self._camera.fps,
                        self._drive.command_timeout_s,
                    )
                )
            )
            async for text in connection:
                refusal = await self._apply(client, text)
                if refusal is not None:
                    await connection.send(encode_racer(Error(refusal)))
        except ConnectionClosed:
            pass
        finally:
            self._clients.discard(client)
            sending_video.cancel()
            await asyncio.gather(sending_video, return_exceptions=True)
            if self._driver is client:
                self._driver = None
                self._drive.stop()

    async def _apply(self, client: _Client, text: str | bytes) -> str | None:
        """Carry out one client message; the reason it was refused, or None."""
        try:
            message: ClientMessage = decode_client(text)
            match message:
                case Drive(left, right):
                    self._driver = client
                    self._drive.drive(left, right)
                case ManualDrive(left, right):
                    self._driver = client
                    self._drive.drive_manual(left, right)
                case Estop(engaged):
                    if engaged:
                        self._drive.engage_estop()
                    else:
                        self._drive.release_estop()
                case SetMaxDuty(max_duty):
                    self._drive.set_max_duty(max_duty)
                case Record(on, label):
                    if on:
                        await self._recorder.start(label, self._drive.applied)
                    else:
                        await self._recorder.stop()
                case Video(on):
                    client.video = on
                case Imu() | Pose() | Marker():
                    # A phone streams whether or not anyone records; idle samples are dropped.
                    if self._recorder.name is not None:
                        self._recorder.add_phone(phone_record(message, time.time()))
        except (ValueError, EstopEngagedError, RecordingError) as error:
            return str(error)
        except OSError as error:
            return f"motors: {error}"
        return None

    async def _read_camera(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            frame = await self._camera.read()
            self._frame_times.append(loop.time())
            self._recorder.add_frame(frame)
            for client in self._clients:
                client.offer(frame)

    def _camera_fps(self) -> float:
        cutoff = asyncio.get_running_loop().time() - _FPS_WINDOW_S
        while self._frame_times and self._frame_times[0] < cutoff:
            self._frame_times.popleft()
        return len(self._frame_times) / _FPS_WINDOW_S

    async def _send_state(self) -> None:
        while True:
            left, right = self._drive.applied
            state = State(
                time.time(),
                left,
                right,
                self._drive.estopped,
                self._drive.max_duty,
                self._recorder.name,
                self._recorder.frames,
                self._camera_fps(),
            )
            broadcast([client.connection for client in self._clients], encode_racer(state))
            await asyncio.sleep(STATE_INTERVAL_S)
