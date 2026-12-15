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
    Overhead,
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
    WireError,
    decode_client,
    decode_overhead,
    encode_frame,
    encode_overhead,
    encode_racer,
    is_overhead,
    phone_record,
)

log = logging.getLogger(__name__)

STATE_INTERVAL_S: Final = 0.1
_FPS_WINDOW_S: Final = 1.0
_FINAL_PHASES: Final = frozenset(RUN_PHASES[-3:])


class _Client:
    """One connection. Holds at most the newest camera frame and the newest overhead picture
    it has not been sent yet, so a slow client drops pictures instead of queueing them."""

    def __init__(self, connection: ServerConnection) -> None:
        self.connection = connection
        self.video = False
        self.overhead = False
        self._camera: bytes | None = None
        self._overhead: bytes | None = None
        self._ready = asyncio.Event()

    def offer_camera(self, data: bytes) -> None:
        if self.video:
            self._camera = data
            self._ready.set()

    def offer_overhead(self, data: bytes) -> None:
        if self.overhead:
            self._overhead = data
            self._ready.set()

    async def send_pictures(self) -> None:
        while True:
            await self._ready.wait()
            self._ready.clear()
            camera, self._camera = self._camera, None
            overhead, self._overhead = self._overhead, None
            try:
                if camera is not None and self.video:
                    await self.connection.send(camera)
                if overhead is not None and self.overhead:
                    await self.connection.send(overhead)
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
        self._overhead_seq = 0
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
        sending_pictures = asyncio.create_task(client.send_pictures())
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
            async for message in connection:
                if isinstance(message, bytes) and is_overhead(message):
                    refusal = self._take_overhead(message)
                else:
                    refusal = await self._apply(client, message)
                if refusal is not None:
                    await connection.send(encode_racer(Error(refusal)))
        except ConnectionClosed:
            pass
        finally:
            self._clients.discard(client)
            sending_pictures.cancel()
            await asyncio.gather(sending_pictures, return_exceptions=True)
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
                    # A run that only watches leaves the stick to the person, and so does one
                    # still waiting for the robot to be put behind the start line.
                    if self._pilot.running and self._run_mode != "watch" and not self._placing:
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
                case Overhead(on):
                    client.overhead = on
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

    def _take_overhead(self, data: bytes) -> str | None:
        """Record an overhead picture from a phone and pass it on to the clients that asked
        for them, stamped with the racer's count and the robot's clock; the reason it was
        refused, or None."""
        try:
            sent = decode_overhead(data)
        except WireError as error:
            return str(error)
        picture = Frame(self._overhead_seq, time.time(), sent.jpeg)
        self._overhead_seq += 1
        self._recorder.add_overhead(picture, sent.t)
        encoded = encode_overhead(picture)
        for client in self._clients:
            client.offer_overhead(encoded)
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

    @property
    def _placing(self) -> bool:
        return self._run is not None and self._run.phase == "placing"

    def _publish(self, status: RunStatus) -> None:
        if self._placing and status.phase != "placing":
            # The stick placed the robot; from here the run drives.
            self._driver = None
            self._drive.stop()
        self._run = status
        broadcast([client.connection for client in self._clients], encode_racer(status))

    async def _read_camera(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            frame = await self._camera.read()
            self._frame_times.append(loop.time())
            self._recorder.add_frame(frame)
            if any(client.video for client in self._clients):
                encoded = encode_frame(frame)
                for client in self._clients:
                    client.offer_camera(encoded)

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
