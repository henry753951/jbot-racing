import asyncio
import logging
import time
from collections import deque
from dataclasses import replace
from types import TracebackType
from typing import Final, Self
from urllib.parse import urlsplit

from websockets.asyncio.server import Server, ServerConnection, broadcast, serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from jbot_racer.drive import DriveController, EstopEngagedError
from jbot_racer.hardware import Camera
from jbot_racer.pilot import PilotError, PilotLauncher
from jbot_racer.recorder import Recorder, RecordingError
from jbot_racer.static import StaticFiles
from jbot_racing_wire import (
    RUN_PHASES,
    WS_PATH,
    ClientMessage,
    Drive,
    Error,
    Estop,
    Frame,
    Hello,
    Imu,
    ManualDrive,
    MapPose,
    Marker,
    PilotView,
    Pose,
    Record,
    RunStatus,
    SetManualRise,
    SetMaxDuty,
    StartRun,
    State,
    StopRun,
    Video,
    WheelCalibration,
    decode_client,
    encode_frame,
    encode_racer,
    phone_record,
)

log = logging.getLogger(__name__)

STATE_INTERVAL_S: Final = 0.1
_FPS_WINDOW_S: Final = 1.0
_FINAL_PHASES: Final = frozenset(RUN_PHASES[-3:])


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
        pilot: PilotLauncher,
        dashboard: StaticFiles,
        host: str,
        port: int,
    ) -> None:
        self._name = name
        self._camera = camera
        self._drive = drive
        self._recorder = recorder
        self._pilot = pilot
        self._run: RunStatus | None = None
        self._run_mode: str | None = None
        self._wheels: WheelCalibration | None = None
        self._run_owner: _Client | None = None
        self._run_stopped_because: str | None = None
        self._run_watch: asyncio.Task[None] | None = None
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
            await self._pilot.stop()
            if self._run_watch is not None:
                await asyncio.gather(self._run_watch, return_exceptions=True)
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
            for preset in self._pilot.presets():
                await connection.send(encode_racer(preset))
            if self._run is not None:
                await connection.send(encode_racer(self._run))
            if self._wheels is not None:
                await connection.send(encode_racer(self._wheels))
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
            if self._run_owner is client and self._pilot.running:
                await self._stop_run("the phone that started the run disconnected")

    async def _apply(self, client: _Client, text: str | bytes) -> str | None:
        """Carry out one client message; the reason it was refused, or None."""
        try:
            message: ClientMessage = decode_client(text)
            match message:
                case Drive(left, right):
                    self._driver = client
                    self._drive.drive(left, right)
                case ManualDrive(left, right):
                    # A run that only watches leaves the stick to the person.
                    if self._pilot.running and self._run_mode != "watch":
                        return "a run is driving; stop it first"
                    self._driver = client
                    self._drive.drive_manual(left, right)
                case Estop(engaged):
                    if engaged:
                        self._drive.engage_estop()
                        if self._pilot.running:
                            await self._stop_run("e-stop")
                    else:
                        self._drive.release_estop()
                case SetMaxDuty(max_duty):
                    self._drive.set_max_duty(max_duty)
                case SetManualRise(per_s):
                    self._drive.set_manual_rise(per_s)
                case Record(on, label):
                    if on:
                        await self._recorder.start(label, self._drive.applied)
                    else:
                        await self._recorder.stop()
                case Video(on):
                    client.video = on
                case StartRun(preset, laps, record):
                    await self._start_run(client, preset, laps, record)
                case StopRun():
                    if self._pilot.running:
                        await self._stop_run("stopped on request")
                case RunStatus() | MapPose() | PilotView() | WheelCalibration():
                    # Only the pilot of the run that is going reports on it.
                    if (
                        self._pilot.running
                        and self._run is not None
                        and message.run == self._run.run
                    ):
                        if isinstance(message, RunStatus):
                            self._publish(message)
                        else:
                            if isinstance(message, WheelCalibration):
                                self._wheels = message
                            clients = [client.connection for client in self._clients]
                            broadcast(clients, encode_racer(message))
                case Imu() | Pose() | Marker():
                    # A phone streams whether or not anyone records; idle samples are dropped.
                    if self._recorder.name is not None:
                        self._recorder.add_phone(phone_record(message, time.time()))
        except (ValueError, EstopEngagedError, RecordingError, PilotError) as error:
            return str(error)
        except OSError as error:
            return f"motors: {error}"
        return None

    async def _start_run(self, client: _Client, preset: str, laps: int, record: bool) -> None:
        if self._drive.estopped:
            raise PilotError("release the e-stop first")
        run = f"{time.strftime('%H%M%S')}-{preset}"
        await self._pilot.start(f"ws://127.0.0.1:{self.port}{WS_PATH}", run, preset, laps, record)
        self._run_mode = next((p.mode for p in self._pilot.presets() if p.name == preset), None)
        self._run_owner = client
        self._run_stopped_because = None
        self._publish(
            RunStatus(
                run=run,
                preset=preset,
                phase="starting",
                message="starting the pilot",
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
        )
        self._run_watch = asyncio.create_task(self._watch_run())

    async def _stop_run(self, because: str) -> None:
        self._run_stopped_because = because
        await self._pilot.stop()

    async def _watch_run(self) -> None:
        """When the pilot exits, stop the motors and make sure the run ends in a final
        phase: the pilot's own, or stopped or failed with the reason."""
        code, last_error = await self._pilot.wait()
        self._drive.stop()
        self._run_owner = None
        run = self._run
        if run is None or run.phase in _FINAL_PHASES:
            return
        because = self._run_stopped_because
        if because is not None:
            self._publish(replace(run, phase="stopped", message=because))
        else:
            reason = last_error or f"the pilot exited with code {code}"
            self._publish(replace(run, phase="failed", message=reason))

    def _publish(self, status: RunStatus) -> None:
        self._run = status
        broadcast([client.connection for client in self._clients], encode_racer(status))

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
