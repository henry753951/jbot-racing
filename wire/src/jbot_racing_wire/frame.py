import struct
from dataclasses import dataclass
from typing import Final

from jbot_racing_wire.codec import WireError

_HEADER: Final = struct.Struct("<Id")


@dataclass(frozen=True, slots=True)
class Frame:
    """One camera picture. `seq` counts frames since the camera started, so gaps show drops.
    `t` is the robot's Unix time in seconds when the racer received the frame."""

    seq: int
    t: float
    jpeg: bytes


def encode_frame(frame: Frame) -> bytes:
    """The binary WebSocket message: little-endian uint32 seq, float64 t, then the JPEG."""
    return _HEADER.pack(frame.seq, frame.t) + frame.jpeg


def decode_frame(data: bytes) -> Frame:
    if len(data) <= _HEADER.size:
        raise WireError("frame shorter than its header")
    seq, t = _HEADER.unpack_from(data)
    return Frame(seq, t, data[_HEADER.size :])
