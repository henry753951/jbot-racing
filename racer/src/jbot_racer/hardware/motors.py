from typing import Protocol


class Motors(Protocol):
    """The two drive wheels. Duty is in [-1, 1]; positive drives the robot forward."""

    def set_duty(self, left: float, right: float) -> None: ...

    def stop(self) -> None: ...
