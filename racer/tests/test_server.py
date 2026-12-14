import asyncio
import sys
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest
from websockets.asyncio.client import ClientConnection, connect

from jbot_racer.drive import DriveController
from jbot_racer.hardware import SimulatedMotors
from jbot_racer.pilot import PilotLauncher
from jbot_racer.recorder import Recorder
from jbot_racer.server import RacerServer
from jbot_racer.static import StaticFiles
from jbot_racing_wire import (
    WS_PATH,
    ClientMessage,
    Drive,
    DriveRecord,
    Error,
    Estop,
    Frame,
    FrameRecord,
    Hello,
    Imu,
    ImuRecord,
    ManualDrive,
    Marker,
    MarkerRecord,
    Overhead,
    OverheadRecord,
    Pose,
    PoseRecord,
    RacerMessage,
    Record,
    SetManualRise,
    SetMaxDuty,
    State,
    Video,
    decode_frame,
    decode_overhead,
    decode_racer,
    encode_client,
    encode_overhead,
    is_overhead,
    read_run,
)

FAKE_PILOT = Path(__file__).with_name("fake_pilot.py")
PRESETS = Path(__file__).with_name("presets.json")
"""Presets for the fake pilot: "laps" finishes, "forever" runs until stopped, "crash" fails."""


class FakeCamera:
    """A camera that delivers the frames a test shows it."""

    width = 64
    height = 48
    fps = 30

    def __init__(self) -> None:
        self._frames: asyncio.Queue[Frame] = asyncio.Queue()
        self._seq = 0

    def show(self, jpeg: bytes) -> Frame:
        self._seq += 1
        frame = Frame(self._seq, float(self._seq), jpeg)
        self._frames.put_nowait(frame)
        return frame

    async def read(self) -> Frame:
        return await self._frames.get()

    async def close(self) -> None:
        pass


@dataclass
class Racer:
    url: str
    port: int
    motors: SimulatedMotors
    camera: FakeCamera
    runs_dir: Path

    @asynccontextmanager
    async def client(self) -> AsyncIterator[ClientConnection]:
        async with connect(self.url) as connection:
            yield connection


@asynccontextmanager
async def racer(
    tmp_path: Path, command_timeout_s: float = 0.1, dashboard_dir: Path | None = None
) -> AsyncIterator[Racer]:
    motors = SimulatedMotors()
    camera = FakeCamera()
    recorder = Recorder(tmp_path, camera_width=64, camera_height=48, camera_fps=30)
    drive = DriveController(
        motors, recorder.add_drive, max_duty=0.3, command_timeout_s=command_timeout_s
    )
    async with RacerServer(
        name="testbot",
        camera=camera,
        drive=drive,
        recorder=recorder,
        pilot=PilotLauncher([sys.executable, str(FAKE_PILOT)], PRESETS),
        dashboard=StaticFiles(dashboard_dir or tmp_path / "no-dashboard"),
        host="127.0.0.1",
        port=0,
    ) as server:
        url = f"ws://127.0.0.1:{server.port}{WS_PATH}"
        yield Racer(url, server.port, motors, camera, tmp_path)
    drive.close()


async def send(connection: ClientConnection, message: ClientMessage) -> None:
    await connection.send(encode_client(message))


async def receive[T: RacerMessage](connection: ClientConnection, kind: type[T]) -> T:
    """The next text message of `kind`, skipping others and frames."""
    async with asyncio.timeout(2):
        while True:
            data = await connection.recv()
            if isinstance(data, str) and isinstance(message := decode_racer(data), kind):
                return message


async def state_where(
    connection: ClientConnection, condition: Callable[[State], bool], within_s: float = 2
) -> State:
    """The first State received for which `condition` holds."""
    async with asyncio.timeout(within_s):
        while not condition(state := await receive(connection, State)):
            pass
        return state


async def receive_frame(connection: ClientConnection) -> Frame:
    async with asyncio.timeout(2):
        while True:
            data = await connection.recv()
            if isinstance(data, bytes):
                return decode_frame(data)


async def eventually(condition: Callable[[], bool]) -> None:
    """Wait until `condition` holds; the motors have no event to wait on."""
    async with asyncio.timeout(2):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.005)


async def test_a_client_gets_hello_then_state(tmp_path: Path) -> None:
    async with racer(tmp_path) as robot, robot.client() as client:
        hello = decode_racer(await client.recv())
        state = await receive(client, State)

    assert hello == Hello("testbot", 64, 48, 30, 0.1)
    assert (state.left, state.right, state.estopped, state.max_duty) == (0.0, 0.0, False, 0.3)
    assert (state.recording, state.recorded_frames) == (None, 0)


async def handled(connection: ClientConnection) -> None:
    """Wait until the racer has handled everything sent so far on `connection`: it answers
    messages in order, and an empty object always gets an Error."""
    await connection.send("{}")
    await receive(connection, Error)


async def until_states(connection: ClientConnection, count: int) -> list[str | bytes]:
    """Everything received up to and including the `count`th State."""
    received: list[str | bytes] = []
    async with asyncio.timeout(2):
        while count:
            received.append(data := await connection.recv())
            if isinstance(data, str) and isinstance(decode_racer(data), State):
                count -= 1
    return received


async def test_frames_go_only_to_clients_that_asked_for_video(tmp_path: Path) -> None:
    async with racer(tmp_path) as robot, robot.client() as watcher, robot.client() as other:
        await send(watcher, Video(on=True))
        await handled(watcher)

        shown = robot.camera.show(b"\xff\xd8jpeg\xff\xd9")
        assert await receive_frame(watcher) == shown

        await send(watcher, Video(on=False))
        await handled(watcher)
        robot.camera.show(b"later")
        for client in (watcher, other):
            received = await until_states(client, 2)
            assert not any(isinstance(data, bytes) for data in received)


async def test_camera_fps_is_measured_over_the_last_second(tmp_path: Path) -> None:
    async with racer(tmp_path) as robot, robot.client() as client:
        for _ in range(5):
            robot.camera.show(b"jpeg")
        await state_where(client, lambda state: state.camera_fps == 5.0)
        await state_where(client, lambda state: state.camera_fps == 0.0, within_s=1.5)


async def test_drive_is_applied_within_max_duty_until_the_command_timeout(tmp_path: Path) -> None:
    async with racer(tmp_path, command_timeout_s=0.5) as robot, robot.client() as client:
        await send(client, Drive(1.0, 0.5))
        await eventually(lambda: robot.motors.left != 0)
        assert (robot.motors.left, robot.motors.right) == pytest.approx((0.3, 0.15))
        state = await state_where(client, lambda state: state.left != 0, within_s=0.4)
        assert (state.left, state.right) == pytest.approx((0.3, 0.15))

        await asyncio.sleep(0.5)
        assert (robot.motors.left, robot.motors.right) == (0.0, 0.0)


async def test_manual_drive_goes_through_the_wheel_calibration(tmp_path: Path) -> None:
    async with racer(tmp_path, command_timeout_s=0.5) as robot, robot.client() as client:
        for _ in range(10):
            await send(client, ManualDrive(0.1, 0.02))
            await asyncio.sleep(0.05)
        # Raw duty 0.02 would leave the right wheel stalled in the deadband.
        assert (robot.motors.left, robot.motors.right) == pytest.approx((0.17, 0.09))


async def test_a_slower_wheel_ramp_keeps_the_stick_from_jumping(tmp_path: Path) -> None:
    async with racer(tmp_path, command_timeout_s=0.5) as robot, robot.client() as client:
        await send(client, SetManualRise(0.2))
        for _ in range(5):
            await send(client, ManualDrive(1.0, 1.0))
            await asyncio.sleep(0.05)
        # About 0.25 s at 0.2 per second is under 0.1 above the deadband; at the default 1.5
        # per second the wheel would be at max_duty, 0.3.
        assert robot.motors.left < 0.07 + 0.1
        await send(client, SetManualRise(50.0))
        assert "wheel ramp" in (await receive(client, Error)).message


async def test_motors_stop_when_the_driving_client_disconnects(tmp_path: Path) -> None:
    async with racer(tmp_path, command_timeout_s=10) as robot, robot.client() as watcher:
        async with robot.client() as driver:
            await send(driver, Drive(0.2, 0.2))
            await eventually(lambda: robot.motors.left == 0.2)
        await eventually(lambda: robot.motors.left == 0.0)

        await send(watcher, Drive(0.2, 0.2))
        await eventually(lambda: robot.motors.left == 0.2)


async def test_the_estop_latches_until_released(tmp_path: Path) -> None:
    async with racer(tmp_path, command_timeout_s=10) as robot, robot.client() as client:
        await send(client, Drive(0.2, 0.2))
        await eventually(lambda: robot.motors.left == 0.2)

        await send(client, Estop(engaged=True))
        await eventually(lambda: robot.motors.left == 0.0)
        await send(client, Drive(0.2, 0.2))
        assert "e-stop" in (await receive(client, Error)).message
        assert (await receive(client, State)).estopped

        await send(client, Estop(engaged=False))
        await send(client, Drive(0.2, 0.2))
        await eventually(lambda: robot.motors.left == 0.2)


async def test_bad_requests_are_answered_with_error_and_the_connection_stays(
    tmp_path: Path,
) -> None:
    async with racer(tmp_path) as robot, robot.client() as client:
        await client.send("{not json")
        assert "not JSON" in (await receive(client, Error)).message
        await client.send('{"type":"drive","left":0.1}')
        assert "expected fields" in (await receive(client, Error)).message
        await send(client, SetMaxDuty(2.0))
        assert "max duty" in (await receive(client, Error)).message
        await send(client, Record(on=True, label="Bad Label"))
        assert "label" in (await receive(client, Error)).message

        await send(client, Drive(0.1, 0.1))
        await eventually(lambda: robot.motors.left == 0.1)


async def test_a_recorded_run_holds_the_frames_and_applied_duty(tmp_path: Path) -> None:
    async with racer(tmp_path, command_timeout_s=10) as robot, robot.client() as client:
        await send(client, Record(on=True, label="lap"))
        name = (await state_where(client, lambda state: state.recording is not None)).recording
        assert name is not None
        robot.camera.show(b"\xff\xd8one")
        await send(client, Drive(0.2, 0.1))
        await eventually(lambda: robot.motors.left == 0.2)
        robot.camera.show(b"\xff\xd8two")
        await state_where(client, lambda state: state.recorded_frames == 2)
        await send(client, Record(on=False, label=""))
        await state_where(client, lambda state: state.recording is None)

    records = list(read_run(tmp_path / name))
    assert [type(record).__name__ for record in records] == [
        "RunMeta",
        "DriveRecord",
        "FrameRecord",
        "DriveRecord",
        "FrameRecord",
    ]
    assert isinstance(records[3], DriveRecord)
    assert (records[3].left, records[3].right) == (0.2, 0.1)
    frame = records[4]
    assert isinstance(frame, FrameRecord)
    assert (tmp_path / name / frame.file).read_bytes() == b"\xff\xd8two"


IMU = Imu(50.0, 0.1, 0.2, 0.3, 0.0, 0.0, 0.1, 0.0, -9.81, 0.0)
POSE = Pose(50.01, 1.0, 0.1, -2.0, 0.0, 0.0, 0.0, 1.0, "normal")
MARKER = Marker(50.02, "start", "datamatrix", *[0.1] * 12)


async def test_phone_samples_are_recorded_in_arrival_order_with_both_clocks(
    tmp_path: Path,
) -> None:
    async with racer(tmp_path) as robot, robot.client() as phone, robot.client() as client:
        await send(client, Record(on=True, label="phone"))
        name = (await state_where(client, lambda state: state.recording is not None)).recording
        assert name is not None
        before = time.time()
        for sample in (IMU, POSE, MARKER):
            await send(phone, sample)
        await handled(phone)
        after = time.time()
        await send(client, Record(on=False, label=""))
        await state_where(client, lambda state: state.recording is None)

    imu, pose, marker = list(read_run(tmp_path / name))[2:]
    assert isinstance(imu, ImuRecord)
    assert isinstance(pose, PoseRecord)
    assert isinstance(marker, MarkerRecord)
    assert (imu.phone_t, pose.phone_t, marker.phone_t) == (50.0, 50.01, 50.02)
    assert before <= imu.t <= pose.t <= marker.t <= after
    assert (pose.x, pose.tracking, marker.payload) == (1.0, "normal", "start")
    assert (robot.motors.left, robot.motors.right) == (0.0, 0.0)


async def test_phone_samples_while_idle_leave_nothing_and_get_no_error(tmp_path: Path) -> None:
    async with racer(tmp_path / "runs") as robot, robot.client() as phone:
        for sample in (IMU, POSE, MARKER):
            await send(phone, sample)
        await phone.send("{}")
        first_error = await receive(phone, Error)

    assert first_error.message == "unknown type None"
    assert not (tmp_path / "runs").exists()


async def receive_overhead(connection: ClientConnection) -> Frame:
    async with asyncio.timeout(2):
        while True:
            data = await connection.recv()
            if isinstance(data, bytes) and is_overhead(data):
                return decode_overhead(data)


def from_phone(seq: int, phone_t: float, jpeg: bytes) -> bytes:
    return encode_overhead(Frame(seq, phone_t, jpeg))


async def test_overhead_pictures_go_on_with_the_racer_count_and_clock_to_who_asked(
    tmp_path: Path,
) -> None:
    async with (
        racer(tmp_path) as robot,
        robot.client() as phone,
        robot.client() as watcher,
        robot.client() as camera_only,
    ):
        await send(watcher, Overhead(on=True))
        await send(camera_only, Video(on=True))
        await handled(watcher)
        await handled(camera_only)

        before = time.time()
        await phone.send(from_phone(41, 50.0, b"\xff\xd8above"))
        picture = await receive_overhead(watcher)
        assert (picture.seq, picture.jpeg) == (0, b"\xff\xd8above")
        assert before <= picture.t <= time.time()

        received = await until_states(camera_only, 2)
        assert not any(isinstance(data, bytes) for data in received)


async def test_a_recorded_run_holds_the_overhead_pictures_with_both_clocks(
    tmp_path: Path,
) -> None:
    async with racer(tmp_path) as robot, robot.client() as phone, robot.client() as client:
        await send(client, Record(on=True, label="above"))
        name = (await state_where(client, lambda state: state.recording is not None)).recording
        assert name is not None
        await phone.send(from_phone(7, 50.0, b"\xff\xd8one"))
        await phone.send(from_phone(8, 50.1, b"\xff\xd8two"))
        await handled(phone)
        await send(client, Record(on=False, label=""))
        await state_where(client, lambda state: state.recording is None)

    first, second = list(read_run(tmp_path / name))[2:]
    assert isinstance(first, OverheadRecord)
    assert isinstance(second, OverheadRecord)
    assert (first.seq, first.phone_t, second.seq, second.phone_t) == (0, 50.0, 1, 50.1)
    assert first.t <= second.t
    assert (tmp_path / name / second.file).read_bytes() == b"\xff\xd8two"


async def test_a_cut_off_overhead_picture_is_refused(tmp_path: Path) -> None:
    async with racer(tmp_path) as robot, robot.client() as phone:
        await phone.send(b"OVHD\x01")
        error = await receive(phone, Error)

    assert error.message == "frame shorter than its header"


async def http_get(port: int, path: str) -> tuple[str, dict[str, str], bytes]:
    """Status line, headers (lowercase names) and body of `GET path`."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
    response = await reader.read()
    writer.close()
    await writer.wait_closed()
    head, _, body = response.partition(b"\r\n\r\n")
    status, *lines = head.decode().split("\r\n")
    fields = (line.partition(":") for line in lines)
    headers = {name.lower(): value.strip() for name, _, value in fields}
    return status, headers, body


async def test_the_dashboard_is_served_from_its_directory(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>dashboard</title>")
    (dist / "assets" / "app-1a2b.js").write_text("console.log('hi')")
    (tmp_path / "secret.txt").write_text("outside the dashboard")

    async with racer(tmp_path / "runs", dashboard_dir=dist) as robot:
        index = await http_get(robot.port, "/")
        asset = await http_get(robot.port, "/assets/app-1a2b.js?v=1")
        missing = await http_get(robot.port, "/assets/nope.js")
        escapes = [
            await http_get(robot.port, path)
            for path in ("/../secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt", "//etc/hosts")
        ]
        async with robot.client() as client:
            assert isinstance(decode_racer(await client.recv()), Hello)

    assert index[0] == "HTTP/1.1 200 OK"
    assert index[1]["content-type"] == "text/html; charset=utf-8"
    assert index[1]["cache-control"] == "no-cache"
    assert index[2] == b"<!doctype html><title>dashboard</title>"
    assert asset[0] == "HTTP/1.1 200 OK"
    assert asset[1]["content-type"] == "text/javascript; charset=utf-8"
    assert asset[2] == b"console.log('hi')"
    assert missing[0].startswith("HTTP/1.1 404")
    for status, _, body in escapes:
        assert status.startswith("HTTP/1.1 404")
        assert b"outside" not in body


async def test_without_a_built_dashboard_the_racer_says_so_and_still_works(
    tmp_path: Path,
) -> None:
    async with racer(tmp_path, dashboard_dir=tmp_path / "missing") as robot:
        status, headers, body = await http_get(robot.port, "/")
        async with robot.client() as client:
            await send(client, Drive(0.1, 0.1))
            await eventually(lambda: robot.motors.left == 0.1)

    assert status.startswith("HTTP/1.1 404")
    assert headers["content-type"].startswith("text/plain")
    assert b"just dashboard-build" in body
    assert body.count(b"\n") == 1
