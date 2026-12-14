"""Driving speed that finds itself: slower after every loss, faster while none comes."""

from dataclasses import replace
from typing import Final

from jbot_track.control import Command, Gains

SLOWER: Final = 0.85
"""The forward command is multiplied by this at a loss."""
FASTER: Final = 1.06
"""... and by this after every `CLEAN_S` seconds of driving without one."""
CLEAN_S: Final = 6.0
LOWEST: Final = 0.6
HIGHEST: Final = 1.4
"""Bounds of the factor on the run's own forward command."""


class AdaptiveSpeed:
    """A `CoursePosition` without a course: the run's gains everywhere but for `base`, scaled
    by `factor`, which falls at each loss and climbs back while the robot keeps the road."""

    def __init__(self) -> None:
        self.factor = 1.0
        self._clean_s = 0.0

    @property
    def segment(self) -> int | None:
        return None

    def start(self) -> None:
        pass

    def line(self) -> None:
        pass

    def lose(self) -> None:
        self.factor = max(LOWEST, self.factor * SLOWER)
        self._clean_s = 0.0

    def step(self, curvature: float, elapsed: float, driven: Command | None) -> None:
        if driven is None:
            return
        self._clean_s += elapsed
        if self._clean_s >= CLEAN_S:
            self.factor = min(HIGHEST, self.factor * FASTER)
            self._clean_s = 0.0

    def gains(self, gains: Gains) -> Gains:
        return replace(gains, base=gains.base * self.factor)
