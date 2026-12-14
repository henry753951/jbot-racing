from typing import Protocol

from jbot_racing_wire import Frame


class CameraError(Exception):
    """The camera stopped delivering frames and will not deliver more."""


class Camera(Protocol):
    """A camera that delivers JPEG frames at its configured size and rate.

    Frames are numbered from 1 as the camera made them; `Frame.t` is the Unix time the racer
    received the frame. One reader at a time; a reader slower than the camera skips to the
    newest frame, so the numbers it sees have gaps.
    """

    @property
    def width(self) -> int: ...

    @property
    def height(self) -> int: ...

    @property
    def fps(self) -> int: ...

    async def read(self) -> Frame:
        """The newest frame not read yet, waiting for one if need be. Raises CameraError once
        the camera has failed."""
        ...

    async def close(self) -> None: ...
