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


OVERHEAD_TAG: Final = b"OVHD"
"""First bytes of an overhead picture's binary message. A camera frame starts with its `seq`,
which would have to reach about 1.15e9 (a year at 30 fps) to begin with the same bytes."""


def encode_overhead(frame: Frame) -> bytes:
    """An overhead picture, from a phone looking down on the track, as a binary WebSocket
    message: OVERHEAD_TAG, then the frame as `encode_frame` puts it. A phone sends `seq` as its
    own count and `t` as its Unix time when the picture was taken; the racer passes it on with
    its own count and the robot's Unix time when it arrived."""
    return OVERHEAD_TAG + encode_frame(frame)


def is_overhead(data: bytes) -> bool:
    return data.startswith(OVERHEAD_TAG)


def decode_overhead(data: bytes) -> Frame:
    if not is_overhead(data):
        raise WireError("not an overhead picture")
    return decode_frame(data[len(OVERHEAD_TAG) :])
