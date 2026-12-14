from dataclasses import dataclass
from typing import Final, cast

from jbot_racing_wire import codec

DEFAULT_PORT: Final = 8770
WS_PATH: Final = "/ws"


@dataclass(frozen=True, slots=True)
class Drive:
    """Wheel duty in [-1, 1]; positive drives the robot forward. The racer clamps it to
    max_duty and stops the motors unless another Drive arrives within the command timeout."""

    left: float
    right: float


@dataclass(frozen=True, slots=True)
class ManualDrive:
    """A person's stick, one command per wheel in [-1, 1]; positive drives forward. The racer
    turns it into duty with the robot's wheel calibration (deadband, how fast a wheel may speed
    up), then treats it as a Drive. The phone and the dashboard send it; pilots send Drive."""

    left: float
    right: float


@dataclass(frozen=True, slots=True)
class Estop:
    """Engage or release the e-stop latch. While engaged nothing moves the motors."""

    engaged: bool


@dataclass(frozen=True, slots=True)
class SetMaxDuty:
    """New duty limit in (0, 1]."""

    max_duty: float


@dataclass(frozen=True, slots=True)
class Record:
    """Start (`on`) or stop a run. `label` becomes part of the run's name."""

    on: bool
    label: str


@dataclass(frozen=True, slots=True)
class Video:
    """Start or stop camera frames on this connection. Off until asked for."""

    on: bool


@dataclass(frozen=True, slots=True)
class Imu:
    """One phone IMU sample in the CoreMotion device frame. `t` is the phone's Unix time in
    seconds. Gyro is rotation rate in rad/s; accel is user acceleration, gravity removed, and
    gravity the gravity vector, both in m/s²."""

    t: float
    gyro_x: float
    gyro_y: float
    gyro_z: float
    accel_x: float
    accel_y: float
    accel_z: float
    gravity_x: float
    gravity_y: float
    gravity_z: float


@dataclass(frozen=True, slots=True)
class Pose:
    """The phone's pose in its ARKit world frame: y up, origin where the session started,
    metres, unit quaternion. `t` is the phone's Unix time in seconds. `tracking` is "normal",
    "limited" or "not_available"; trust the pose only while it is "normal"."""

    t: float
    x: float
    y: float
    z: float
    qx: float
    qy: float
    qz: float
    qw: float
    tracking: str


@dataclass(frozen=True, slots=True)
class Marker:
    """A printed code the phone sees, in the same frame and clock as Pose. `symbology` is
    "datamatrix", "qr" or "aztec". Corners 0 to 3 are the code's top-left, top-right,
    bottom-right and bottom-left as printed, in metres."""

    t: float
    payload: str
    symbology: str
    x0: float
    y0: float
    z0: float
    x1: float
    y1: float
    z1: float
    x2: float
    y2: float
    z2: float
    x3: float
    y3: float
    z3: float


@dataclass(frozen=True, slots=True)
class Hello:
    """Sent once when a client connects. `camera_fps` is the configured rate."""

    name: str
    camera_width: int
    camera_height: int
    camera_fps: int
    command_timeout_s: float


@dataclass(frozen=True, slots=True)
class State:
    """`t` is the robot's Unix time in seconds. `left`/`right` are the duty the motors have
    now, after the safety rules. `recording` is the current run's name. `camera_fps` is the
    measured rate, 0 when the camera delivers nothing."""

    t: float
    left: float
    right: float
    estopped: bool
    max_duty: float
    recording: str | None
    recorded_frames: int
    camera_fps: float


@dataclass(frozen=True, slots=True)
class Error:
    """A request the racer refused."""

    message: str


type PhoneSample = Imu | Pose | Marker
type ClientMessage = Drive | ManualDrive | Estop | SetMaxDuty | Record | Video | PhoneSample
type RacerMessage = Hello | State | Error

_CLIENT: Final[dict[str, type]] = {
    "drive": Drive,
    "manual_drive": ManualDrive,
    "estop": Estop,
    "set_max_duty": SetMaxDuty,
    "record": Record,
    "video": Video,
    "imu": Imu,
    "pose": Pose,
    "marker": Marker,
}
_RACER: Final[dict[str, type]] = {"hello": Hello, "state": State, "error": Error}


def encode_client(message: ClientMessage) -> str:
    return codec.encode(message, _CLIENT)


def decode_client(text: str | bytes) -> ClientMessage:
    """Raises WireError for anything that is not a well-formed client message."""
    return cast(ClientMessage, codec.decode(text, _CLIENT))


def encode_racer(message: RacerMessage) -> str:
    return codec.encode(message, _RACER)


def decode_racer(text: str | bytes) -> RacerMessage:
    """Raises WireError for anything that is not a well-formed racer message."""
    return cast(RacerMessage, codec.decode(text, _RACER))
