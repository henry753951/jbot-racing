import asyncio
import selectors
from collections.abc import Callable, Coroutine
from typing import Any

import pytest

from jbot_racer.hardware import SimulatedMotors

type RunVirtual = Callable[[Coroutine[Any, Any, None]], None]


class _VirtualClockLoop(asyncio.SelectorEventLoop):
    """An event loop whose clock jumps to the next timer instead of waiting for it."""

    def __init__(self) -> None:
        self.now = 0.0
        super().__init__(_JumpingSelector(self))

    def time(self) -> float:
        return self.now


class _JumpingSelector(selectors.DefaultSelector):
    def __init__(self, loop: _VirtualClockLoop) -> None:
        super().__init__()
        self._loop = loop

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        events = super().select(0)
        if not events and timeout is not None:
            self._loop.now += timeout
        return events


@pytest.fixture
def run_virtual() -> RunVirtual:
    """Run a coroutine on a virtual clock: loop timers fire at once, in order."""

    def run(main: Coroutine[Any, Any, None]) -> None:
        loop = _VirtualClockLoop()
        try:
            loop.run_until_complete(main)
        finally:
            loop.close()

    return run


class StubbornMotors(SimulatedMotors):
    """Motors whose first `refusals` stops fail as an I2C error does, leaving them running."""

    def __init__(self, refusals: int) -> None:
        super().__init__()
        self.refusals = refusals

    def stop(self) -> None:
        if self.refusals:
            self.refusals -= 1
            raise OSError(121, "Remote I/O error")
        super().stop()
