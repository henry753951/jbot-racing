"""The course, learned lap by lap: which segments follow the start line, how long each is, and
what speed each may take.

The camera still steers; the course only changes the gains. Lengths are in command-seconds,
the forward command integrated over time, which stands in for distance: above the deadband a
wheel's speed is about proportional to its command. Curvature is 1 / marker side, positive
right, as everywhere in `track`.
"""

import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from statistics import fmean
from typing import Final, Literal, Protocol, cast, get_args

from jbot_track.control import DEADBAND, Command, Gains

Kind = Literal["straight", "left", "right"]

TURN_IN: Final = 0.8
"""|curvature| from which the robot is in a turn. With 0.8 and `TURN_OUT` 0.4, every lap of
three clean 3-lap runs (base 0.13 and 0.15) split into the same 15 segments; with 0.6 and 0.3
the short straights inside the S-bends came and went."""
TURN_OUT: Final = 0.4
"""|curvature| under which a turn has ended."""
SETTLE_S: Final = 0.1
"""How long the curvature must say so before the segment changes."""
LENGTH_SLACK: Final = 0.5
"""A segment may end this fraction of its length sooner or later than learned and still match."""
LENGTH_FLOOR: Final = 0.03
"""Command-seconds of slack every segment gets on top, for the short ones."""
BRIEF: Final = 0.1
"""A straight learned shorter than this, in command-seconds, may go unseen between turns."""


class CourseError(ValueError):
    """A course cannot be learned or read; the message says why in one line."""


@dataclass(frozen=True)
class Segment:
    kind: Kind
    length: float
    """Command-seconds from this segment's start to the next one's."""
    boost: float = 0.0
    """Straights: `Gains.boost` up to the brake zone."""
    brake: float = 0.3
    """Straights: the last fraction of `length`, driven without boost."""
    base: float | None = None
    """`Gains.base` here and in the brake zone of the straight before; None keeps the run's."""


@dataclass(frozen=True)
class Course:
    """The segments from the start line round to it again."""

    segments: tuple[Segment, ...]


class CoursePosition(Protocol):
    """What the pilot tells about the robot's way round, and the gains it gets back."""

    @property
    def segment(self) -> int | None:
        """The segment the robot is in, counted from the start line; None when unknown."""
        ...

    def start(self) -> None:
        """The start line came into view as the run began: the robot starts on it."""

    def line(self) -> None:
        """The start line came into view, a lap after the last time."""

    def lose(self) -> None:
        """The robot lost the road and backs out."""

    def step(self, curvature: float, elapsed: float, driven: Command | None) -> None:
        """The filtered curvature of a frame, `elapsed` seconds after the last, over which the
        robot drove `driven` (None: it stood)."""

    def gains(self, gains: Gains) -> Gains:
        """The gains to drive the next command with, from the run's."""
        ...


class Unmapped:
    """No course: the run's gains everywhere."""

    @property
    def segment(self) -> int | None:
        return None

    def start(self) -> None:
        pass

    def line(self) -> None:
        pass

    def lose(self) -> None:
        pass

    def step(self, curvature: float, elapsed: float, driven: Command | None) -> None:
        pass

    def gains(self, gains: Gains) -> Gains:
        return gains


UNMAPPED: Final = Unmapped()


class SegmentSplitter:
    """Splits the curvature stream into straights and turns, with hysteresis: a turn starts at
    `TURN_IN` and ends under `TURN_OUT`, either only after `SETTLE_S`."""

    def __init__(self, kind: Kind = "straight") -> None:
        self.kind: Kind = kind
        self._next: Kind | None = None
        self._held = 0.0

    def step(self, curvature: float, elapsed: float) -> bool:
        """Takes one frame's curvature, `elapsed` seconds after the last; True when `kind`
        changed with it."""
        seen = _kind_seen(curvature, self.kind)
        if seen == self.kind:
            self._next, self._held = None, 0.0
            return False
        if seen != self._next:
            self._next, self._held = seen, 0.0
        self._held += elapsed
        if self._held < SETTLE_S:
            return False
        self.kind, self._next, self._held = seen, None, 0.0
        return True


class CourseLearner:
    """Records every lap from one counted start-line crossing to the next; `course()` makes
    them into a course. A loss throws away the lap it happens in."""

    def __init__(self) -> None:
        self._splitter = SegmentSplitter()
        self._laps: list[list[tuple[Kind, float]]] = []
        self._lap: list[tuple[Kind, float]] | None = None
        self._progress = 0.0

    @property
    def segment(self) -> int | None:
        return None if self._lap is None else len(self._lap)

    @property
    def laps(self) -> int:
        """Laps recorded whole."""
        return len(self._laps)

    def start(self) -> None:
        pass

    def line(self) -> None:
        if self._lap is not None:
            self._lap.append((self._splitter.kind, self._progress))
            self._laps.append(self._lap)
        self._lap = []
        self._progress = 0.0

    def lose(self) -> None:
        self._lap = None

    def step(self, curvature: float, elapsed: float, driven: Command | None) -> None:
        self._progress += _forward(driven) * elapsed
        ended = self._splitter.kind
        if self._splitter.step(curvature, elapsed):
            if self._lap is not None:
                self._lap.append((ended, self._progress))
            self._progress = 0.0

    def gains(self, gains: Gains) -> Gains:
        return gains

    def course(self) -> Course:
        """The segments of the recorded laps, each as long as its mean. Raises CourseError
        when no lap was recorded whole or the laps disagree on the order of the segments."""
        if not self._laps:
            raise CourseError("no lap from one start-line crossing to the next was recorded")
        orders: list[list[Kind]] = [[kind for kind, _ in lap] for lap in self._laps]
        if any(order != orders[0] for order in orders):
            raise CourseError(
                "the laps disagree: " + " / ".join(" ".join(order) for order in orders)
            )
        return Course(
            tuple(
                Segment(kind, fmean(lap[index][1] for lap in self._laps))
                for index, kind in enumerate(orders[0])
            )
        )


class CourseTracker:
    """Follows the robot round a learned course and gives the gains of the segment it is in.

    A counted crossing puts it at the start of segment 0, and so does the first `start()` of a
    run: from a standing start just behind the line, the first straight of three logged runs
    measured 0.318-0.323 command-seconds to its end, as from a crossing (0.32). A change to a
    kind other than the next segment's, a segment that ends far from its learned length, a
    change past the last segment, and a loss each leave it lost: the run's gains until the next
    counted crossing. A brief straight that goes unseen between two turns is skipped."""

    def __init__(self, course: Course) -> None:
        if not course.segments:
            raise CourseError("the course has no segments")
        self._segments = course.segments
        self._splitter = SegmentSplitter(course.segments[0].kind)
        self._index: int | None = None
        self._started = False
        self._progress = 0.0

    @property
    def segment(self) -> int | None:
        return self._index

    def start(self) -> None:
        if not self._started:
            self.line()

    def line(self) -> None:
        self._index, self._started, self._progress = 0, True, 0.0
        self._splitter = SegmentSplitter(self._segments[0].kind)

    def lose(self) -> None:
        self._index = None

    def step(self, curvature: float, elapsed: float, driven: Command | None) -> None:
        self._progress += _forward(driven) * elapsed
        if not self._splitter.step(curvature, elapsed) or self._index is None:
            return
        following = self._index + 1
        length = self._segments[self._index].length
        if self._brief_straight_skipped(following):
            length += self._segments[following].length
            following += 1
        if (
            following >= len(self._segments)
            or self._splitter.kind != self._segments[following].kind
            or not _fits(self._progress, length)
        ):
            self.lose()
            return
        self._index, self._progress = following, 0.0

    def _brief_straight_skipped(self, following: int) -> bool:
        """Whether the turn just seen is the one after a brief straight at `following`."""
        if following + 1 >= len(self._segments):
            return False
        brief = self._segments[following]
        return (
            brief.kind == "straight"
            and brief.length < BRIEF
            and self._splitter.kind != "straight"
            and self._splitter.kind == self._segments[following + 1].kind
        )

    def gains(self, gains: Gains) -> Gains:
        if self._index is None:
            return gains
        here = self._segments[self._index]
        after = self._segments[(self._index + 1) % len(self._segments)]
        base = gains.base if here.base is None else here.base
        boost = 0.0
        if here.kind == "straight":
            if self._progress < here.length * (1 - here.brake):
                boost = here.boost
            elif after.base is not None:
                base = after.base
        return replace(gains, base=base, boost=boost)


def load_course(path: Path) -> Course:
    """Read a course `save_course` wrote, perhaps edited since. Raises CourseError for a file
    that cannot be read or does not hold one."""
    try:
        data = json.loads(path.read_text())
        segments = tuple(_segment(item) for item in data["segments"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise CourseError(f"{path}: {error}") from None
    if not segments:
        raise CourseError(f"{path}: no segments")
    return Course(segments)


def save_course(course: Course, path: Path) -> None:
    path.write_text(
        json.dumps({"segments": [asdict(segment) for segment in course.segments]}, indent=1)
    )


def _segment(item: dict[str, object]) -> Segment:
    segment = Segment(
        kind=cast(Kind, item["kind"]),
        length=float(cast(float, item["length"])),
        boost=float(cast(float, item.get("boost", 0.0))),
        brake=float(cast(float, item.get("brake", 0.3))),
        base=None if item.get("base") is None else float(cast(float, item["base"])),
    )
    if segment.kind not in get_args(Kind):
        raise ValueError(f"kind {segment.kind!r} is not one of {', '.join(get_args(Kind))}")
    if not (segment.length >= 0 and segment.boost >= 0 and 0 <= segment.brake <= 1):
        raise ValueError(f"length and boost must be >= 0 and brake in [0, 1]: {item}")
    if segment.base is not None and not segment.base > 0:
        raise ValueError(f"base must be positive: {item}")
    return segment


def _kind_seen(curvature: float, kind: Kind) -> Kind:
    turn: Kind = "right" if curvature > 0 else "left"
    if abs(curvature) >= TURN_IN:
        return turn
    if kind != "straight" and abs(curvature) <= TURN_OUT:
        return "straight"
    return kind


def _fits(progress: float, length: float) -> bool:
    return abs(progress - length) <= LENGTH_SLACK * length + LENGTH_FLOOR


def _forward(command: Command | None) -> float:
    """The robot's forward command: the mean of its wheels' commands above the deadband."""
    if command is None:
        return 0.0
    return (_above_deadband(command.left) + _above_deadband(command.right)) / 2


def _above_deadband(duty: float) -> float:
    return math.copysign(max(abs(duty) - DEADBAND, 0.0), duty)
