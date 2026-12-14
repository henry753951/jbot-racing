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
class SetManualRise:
    """How fast either wheel may speed up under `ManualDrive`, duty per second, in
    [0.2, 20]; lower keeps a wheel from spinning on the poster. The racer starts at 1.5 and
    does not report it: a client that changes it keeps and resends its own value."""

    per_s: float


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
class Overhead:
    """Start or stop overhead pictures (`encode_overhead`) on this connection: what a phone
    above the track sends the racer. Off until asked for; a phone that sends them needs no
    message first."""

    on: bool


@dataclass(frozen=True, slots=True)
class StartRun:
    """Start the onboard pilot with one of the racer's `RunPreset`s for `laps` laps, from just
    behind the start line; `record` records the run. Refused while a run is going."""

    preset: str
    laps: int
    record: bool


@dataclass(frozen=True, slots=True)
class StopRun:
    """Stop the run that is going, if any; the motors stop with it."""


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
class RunPreset:
    """One way the onboard pilot can drive, offered for `StartRun`. Sent after Hello, one
    message per preset. `mode` is "follow" or "course"."""

    name: str
    mode: str
    description: str


RUN_PHASES: Final = ("starting", "placing", "countdown", "running", "finished", "failed", "stopped")
"""A run's phases in order; the last three are final. "placing" waits for the robot to be put
just behind the start line, facing along the track."""


@dataclass(frozen=True, slots=True)
class RunStatus:
    """How the run started by `StartRun` is going, a few times a second and on every change
    of phase. The pilot sends it to the racer, which passes it on to every client and sends
    the latest to a client that connects. Times are seconds since the robot started driving;
    `last_lap_s` and `best_lap_s` are 0 before the first lap. `curvature` (1 / marker side,
    positive right) and `quality` are the pilot's latest vote; `start_line` whether the start
    line is in view just ahead."""

    run: str
    preset: str
    phase: str
    message: str
    laps: int
    lap: int
    losses: int
    elapsed_s: float
    last_lap_s: float
    best_lap_s: float
    start_line: bool
    curvature: float
    quality: float


@dataclass(frozen=True, slots=True)
class MapPose:
    """Where the pilot of the run that is going places the robot on the poster map, several
    times a second; passed on by the racer like RunStatus. `x`, `y` are map pixels (x right,
    y down, 100 to a marker side) of `track`'s poster picture, `heading` the forward direction
    in radians in that frame (positive turns right). `s` is marker sides driven along the
    centreline since the start line. `fit` is how well the camera matches the map there:
    above 1.6 good, below 1.2 poor."""

    run: str
    x: float
    y: float
    heading: float
    s: float
    fit: float


@dataclass(frozen=True, slots=True)
class PilotView:
    """What the pilot of the run that is going sees, about 5 times a second; passed on by the
    racer like MapPose. Robot frame: origin at the robot, z forward, x right, marker sides.

    `curvature` is the chosen arc (1 / marker side, positive right), `quality` its score
    (above 1.6 good, below 1.2 poor), `dash` its dash support (0 to 1), `start_line` whether
    the start line is just ahead, `left`/`right` the duty last sent. `scores` holds the
    candidate arcs' scores, comma-separated, one per curvature from -3.0 to 3.0 in steps of
    0.1, each `look` marker sides long. `cells` is the ground ahead, `cells_wide` by
    `cells_deep` characters row by row from the farthest row, each left to right, spanning
    `x_min` to `x_max` and `z_min` to `z_max`: '.' white, 'g' green edge, 'd' dark (dashes,
    the start line, markers), ' ' not seen."""

    run: str
    curvature: float
    quality: float
    dash: float
    start_line: bool
    left: float
    right: float
    look: float
    scores: str
    cells: str
    cells_wide: int
    cells_deep: int
    x_min: float
    x_max: float
    z_min: float
    z_max: float


@dataclass(frozen=True, slots=True)
class WheelCalibration:
    """What a calibration run measured, once when it ends; the racer passes it on and repeats
    the latest after Hello. Deadbands are the duty at which each wheel starts to move the
    robot; `forward` is marker sides per second per unit of duty above the deadband with both
    wheels forward, `turn` radians per second to the right per unit of wheel difference
    (left minus right, each above its deadband). `t` is the robot's Unix time of the measurement."""

    run: str
    left_deadband: float
    right_deadband: float
    forward: float
    turn: float
    t: float


@dataclass(frozen=True, slots=True)
class Error:
    """A request the racer refused."""

    message: str


type PhoneSample = Imu | Pose | Marker
type ClientMessage = (
    Drive
    | ManualDrive
    | Estop
    | SetMaxDuty
    | SetManualRise
    | Record
    | Video
    | Overhead
    | StartRun
    | StopRun
    | RunStatus
    | MapPose
    | PilotView
    | WheelCalibration
    | PhoneSample
)
type RacerMessage = (
    Hello | State | RunPreset | RunStatus | MapPose | PilotView | WheelCalibration | Error
)

_CLIENT: Final[dict[str, type]] = {
    "drive": Drive,
    "manual_drive": ManualDrive,
    "estop": Estop,
    "set_max_duty": SetMaxDuty,
    "set_manual_rise": SetManualRise,
    "record": Record,
    "video": Video,
    "overhead": Overhead,
    "start_run": StartRun,
    "stop_run": StopRun,
    "run_status": RunStatus,
    "map_pose": MapPose,
    "pilot_view": PilotView,
    "wheel_calibration": WheelCalibration,
    "imu": Imu,
    "pose": Pose,
    "marker": Marker,
}
_RACER: Final[dict[str, type]] = {
    "hello": Hello,
    "state": State,
    "run_preset": RunPreset,
    "run_status": RunStatus,
    "map_pose": MapPose,
    "pilot_view": PilotView,
    "wheel_calibration": WheelCalibration,
    "error": Error,
}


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
