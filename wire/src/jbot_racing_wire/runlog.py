from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final, cast

from jbot_racing_wire import codec
from jbot_racing_wire.messages import Imu, Marker, PhoneSample, Pose

LOG_NAME: Final = "log.jsonl"
FRAMES_DIR: Final = "frames"
OVERHEAD_DIR: Final = "overhead"


@dataclass(frozen=True, slots=True)
class RunMeta:
    """First record of every run. `started_t` is the robot's Unix time in seconds."""

    name: str
    label: str
    started_t: float
    camera_width: int
    camera_height: int
    camera_fps: int


@dataclass(frozen=True, slots=True)
class FrameRecord:
    """A recorded frame. `file` is relative to the run directory."""

    seq: int
    t: float
    file: str


@dataclass(frozen=True, slots=True)
class OverheadRecord:
    """A recorded overhead picture. `t` is the robot's clock when it arrived, `phone_t` the
    phone's when it was taken; `seq` is the racer's count; `file` is relative to the run
    directory."""

    t: float
    phone_t: float
    seq: int
    file: str


@dataclass(frozen=True, slots=True)
class DriveRecord:
    """The duty the motors got from `t` on, after the safety rules, until the next one."""

    t: float
    left: float
    right: float


@dataclass(frozen=True, slots=True)
class ImuRecord:
    """An Imu sample; `t` is the robot's clock when it arrived, `phone_t` the sample's own."""

    t: float
    phone_t: float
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
class PoseRecord:
    """A Pose sample; `t` is the robot's clock when it arrived, `phone_t` the sample's own."""

    t: float
    phone_t: float
    x: float
    y: float
    z: float
    qx: float
    qy: float
    qz: float
    qw: float
    tracking: str


@dataclass(frozen=True, slots=True)
class MarkerRecord:
    """A Marker sample; `t` is the robot's clock when it arrived, `phone_t` the sample's own."""

    t: float
    phone_t: float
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


type PhoneRecord = ImuRecord | PoseRecord | MarkerRecord
type RunRecord = RunMeta | FrameRecord | OverheadRecord | DriveRecord | PhoneRecord

_RECORDS: Final[dict[str, type]] = {
    "meta": RunMeta,
    "frame": FrameRecord,
    "overhead": OverheadRecord,
    "drive": DriveRecord,
    "imu": ImuRecord,
    "pose": PoseRecord,
    "marker": MarkerRecord,
}
_PHONE_RECORDS: Final[dict[type, type]] = {Imu: ImuRecord, Pose: PoseRecord, Marker: MarkerRecord}


def phone_record(sample: PhoneSample, received_t: float) -> PhoneRecord:
    """The run log record for a phone sample that reached the robot at `received_t`."""
    fields = asdict(sample)
    return _PHONE_RECORDS[type(sample)](t=received_t, phone_t=fields.pop("t"), **fields)


def frame_file(seq: int) -> str:
    return f"{FRAMES_DIR}/{seq:06d}.jpg"


def overhead_file(seq: int) -> str:
    return f"{OVERHEAD_DIR}/{seq:06d}.jpg"


def encode_record(record: RunRecord) -> str:
    """One line of the run log, without the newline."""
    return codec.encode(record, _RECORDS)


def read_run(run_dir: Path) -> Iterator[RunRecord]:
    """The run's records in the order they were written. Raises WireError on a bad line,
    except a truncated last line, which a run cut off by power loss ends with."""
    lines = (run_dir / LOG_NAME).read_text().split("\n")
    complete, tail = lines[:-1], lines[-1]
    for line in complete:
        yield cast(RunRecord, codec.decode(line, _RECORDS))
    if tail:
        try:
            yield cast(RunRecord, codec.decode(tail, _RECORDS))
        except codec.WireError:
            return
