"""Pace notes: the curvature of a clean lap by distance from the start line, so the pilot can
give up its boost before a bend instead of in it and hold it on a known straight.

The camera still steers. Distance is in command-seconds, the forward command integrated over
time, as in `course`; curvature is 1 / marker side, positive right.
"""

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

import numpy as np
from numpy.typing import NDArray

from jbot_track.control import Command, Gains

PREVIEW_S: Final = 0.3
"""How far ahead the notes are read, in seconds of driving at the present forward command:
the time the robot needs to shed its straight-line speed, and the camera's latency."""
PREVIEW_FLOOR: Final = 0.03
"""Command-seconds read ahead at least, for a robot that is slow or standing."""
LENIENT: Final = 2.0
"""`Gains.straight` on the notes: the boost they allow fades only by this |curvature| of the
camera's own vote, so a correction on a straight does not cost the speed."""


class PaceError(ValueError):
    """Pace notes cannot be read; the message says why in one line."""


@dataclass(frozen=True)
class PaceNotes:
    """A lap's curvature, sampled every `step` command-seconds from where the start line comes
    into view round to there again."""

    step: float
    curvature: tuple[float, ...]

    @property
    def lap(self) -> float:
        """The lap's length, command-seconds."""
        return self.step * len(self.curvature)

    def at(self, progress: NDArray[np.float64]) -> NDArray[np.float64]:
        """The curvature at each `progress`, command-seconds from the line; laps wrap."""
        index = np.floor(progress / self.step).astype(np.intp) % len(self.curvature)
        return np.asarray(self.curvature, np.float64)[index]

    def tightest(self, start: float, end: float) -> float:
        """The largest |curvature| from `start` to `end`, command-seconds from the line."""
        samples = np.arange(start, max(end, start) + self.step, self.step)
        return float(np.max(np.abs(self.at(samples))))


def load_notes(path: Path) -> PaceNotes:
    """Read notes `save_notes` wrote. Raises PaceError for a file that does not hold them."""
    try:
        data = json.loads(path.read_text())
        notes = PaceNotes(float(data["step"]), tuple(float(k) for k in data["curvature"]))
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise PaceError(f"{path}: {error}") from None
    if not notes.curvature or not notes.step > 0:
        raise PaceError(f"{path}: no curvatures, or no step between them")
    return notes


def save_notes(notes: PaceNotes, path: Path) -> None:
    path.write_text(
        json.dumps({"step": notes.step, "curvature": [round(k, 3) for k in notes.curvature]})
    )


class PaceLearner:
    """A `CoursePosition` that changes no gains and records every clean lap between counted
    crossings; `notes()` makes them into pace notes. A loss throws its lap away."""

    def __init__(self) -> None:
        self._lap: list[tuple[float, float]] | None = None
        self._laps: list[list[tuple[float, float]]] = []
        self._progress = 0.0

    @property
    def segment(self) -> int | None:
        return None

    def start(self) -> None:
        pass

    def line(self) -> None:
        if self._lap:
            self._laps.append(self._lap)
        self._lap, self._progress = [], 0.0

    def lose(self) -> None:
        self._lap = None

    def step(self, curvature: float, elapsed: float, driven: Command | None) -> None:
        if self._lap is None or driven is None:
            return
        self._progress += driven.speed * elapsed
        if not self._lap or self._progress > self._lap[-1][0]:
            self._lap.append((self._progress, curvature))

    def gains(self, gains: Gains) -> Gains:
        return gains

    def notes(self) -> PaceNotes:
        """Raises PaceError when no lap ran clean from one crossing to the next."""
        if not self._laps:
            raise PaceError("no clean lap from one start-line crossing to the next")
        return notes_from_laps(self._laps)


def notes_from_laps(laps: list[list[tuple[float, float]]], samples: int = 500) -> PaceNotes:
    """Notes from clean laps, each the (progress, filtered curvature) of its frames. Every lap
    is stretched to the mean length; a place is as bent as the lower middle of the laps say,
    so a correction the robot made on a straight in one lap is not taken for a bend."""
    length = float(np.mean([lap[-1][0] for lap in laps]))
    share = np.linspace(0.0, 1.0, samples, endpoint=False)
    seen = np.array(
        [np.interp(share * lap[-1][0], [p for p, _ in lap], [k for _, k in lap]) for lap in laps]
    )
    order = np.argsort(np.abs(seen), axis=0)[(len(laps) - 1) // 2]
    curvature = seen[order, np.arange(samples)]
    return PaceNotes(length / samples, tuple(float(k) for k in curvature))


class PaceTracker:
    """A `CoursePosition` that knows the lap: it keeps the robot's place on the notes and gives
    gains that allow `Gains.boost` only where the notes are straighter than `Gains.straight`
    for `PREVIEW_S` ahead: the boost is gone before the bend, and the law's own slowing takes
    the bend. Slowing the base early as well cost 1.2 s a lap in the short straights between
    the bends.

    The place is counted from the start line (a crossing, or the line the run starts on):
    six laps, with and without boost, measured 2.14-2.16 command-seconds each. A loss leaves
    it unknown until the next crossing: the run's gains without boost meanwhile."""

    def __init__(self, notes: PaceNotes) -> None:
        self._notes = notes
        self._progress: float | None = None
        self._speed = 0.0

    @property
    def segment(self) -> int | None:
        return None

    def start(self) -> None:
        if self._progress is None:
            self.line()

    def line(self) -> None:
        self._progress = 0.0

    def lose(self) -> None:
        self._progress = None

    def step(self, curvature: float, elapsed: float, driven: Command | None) -> None:
        self._speed = 0.0 if driven is None else driven.speed
        if self._progress is not None:
            self._progress = (self._progress + self._speed * elapsed) % self._notes.lap

    def gains(self, gains: Gains) -> Gains:
        if self._progress is None:
            return replace(gains, boost=0.0)
        reach = max(PREVIEW_FLOOR, PREVIEW_S * self._speed)
        ahead = self._notes.tightest(self._progress, self._progress + reach)
        place = np.array([self._progress, self._progress + gains.lead * self._speed])
        here, soon = self._notes.at(place)
        return replace(
            gains,
            boost=gains.boost * max(0.0, 1.0 - ahead / gains.straight),
            straight=LENIENT,
            turn_in=float(soon - here),
        )
