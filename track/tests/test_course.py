from pathlib import Path

import pytest

from jbot_track.control import Command, Gains, compensate
from jbot_track.course import (
    Course,
    CourseError,
    CourseLearner,
    CoursePosition,
    CourseTracker,
    Kind,
    Segment,
    SegmentSplitter,
    load_course,
    save_course,
)

FRAME_S = 1 / 30
SPEED = 0.15
CURVATURE: dict[Kind, float] = {"straight": 0.0, "left": -1.5, "right": 1.5}


def drive(position: CoursePosition, kind: Kind, seconds: float, speed: float = SPEED) -> None:
    """Frames of `kind` for `seconds`, both wheels at `speed` above the deadband."""
    driven = Command(compensate(speed), compensate(speed), speed)
    for _ in range(round(seconds / FRAME_S)):
        position.step(CURVATURE[kind], FRAME_S, driven)


def lap(position: CoursePosition, plan: list[tuple[Kind, float]]) -> None:
    position.line()
    for kind, seconds in plan:
        drive(position, kind, seconds)


PLAN: list[tuple[Kind, float]] = [("straight", 2.0), ("right", 1.0), ("straight", 0.5)]


def learned(plan: list[tuple[Kind, float]] = PLAN, laps: int = 2) -> Course:
    learner = CourseLearner()
    for _ in range(laps):
        lap(learner, plan)
    learner.line()
    return learner.course()


def test_a_turn_starts_and_ends_only_once_the_curvature_has_settled() -> None:
    splitter = SegmentSplitter()
    assert not splitter.step(1.0, 0.05)
    assert splitter.kind == "straight"
    assert splitter.step(1.0, 0.05)
    assert splitter.kind == "right"
    assert not splitter.step(0.5, 0.2)
    assert splitter.kind == "right"
    assert not splitter.step(-1.0, 0.05)
    assert splitter.step(-1.0, 0.05)
    assert splitter.kind == "left"
    assert not splitter.step(0.0, 0.05)
    assert splitter.step(0.0, 0.05)
    assert splitter.kind == "straight"


def test_learning_measures_each_segment_between_crossings() -> None:
    course = learned()
    assert [segment.kind for segment in course.segments] == ["straight", "right", "straight"]
    lengths = [segment.length for segment in course.segments]
    assert lengths == pytest.approx([2.0 * SPEED, 1.0 * SPEED, 0.5 * SPEED], abs=0.03)


def test_laps_that_disagree_are_refused() -> None:
    learner = CourseLearner()
    lap(learner, PLAN)
    lap(learner, [("straight", 2.0), ("left", 1.0), ("straight", 0.5)])
    learner.line()
    with pytest.raises(CourseError, match="disagree"):
        learner.course()


def test_a_lap_with_a_loss_is_not_learned() -> None:
    learner = CourseLearner()
    lap(learner, PLAN)
    learner.lose()
    lap(learner, PLAN)
    with pytest.raises(CourseError, match="no lap"):
        learner.course()
    learner.line()
    assert learner.laps == 1


def boosted(course: Course) -> Course:
    first, turn, last = course.segments
    return Course(
        (
            Segment(first.kind, first.length, boost=0.2, brake=0.25),
            Segment(turn.kind, turn.length, base=0.1),
            last,
        )
    )


def test_a_straight_is_boosted_until_its_brake_zone() -> None:
    tracker = CourseTracker(boosted(learned()))
    tracker.line()
    drive(tracker, "straight", 1.0)
    assert tracker.gains(Gains(base=0.15)) == Gains(base=0.15, boost=0.2)
    drive(tracker, "straight", 0.8)
    assert tracker.gains(Gains(base=0.15)) == Gains(base=0.1, boost=0.0)


def test_a_turn_takes_its_own_base() -> None:
    tracker = CourseTracker(boosted(learned()))
    tracker.line()
    drive(tracker, "straight", 2.0)
    drive(tracker, "right", 0.3)
    assert tracker.segment == 1
    assert tracker.gains(Gains(base=0.15)) == Gains(base=0.1, boost=0.0)


def test_a_turn_the_wrong_way_loses_the_course_until_the_line() -> None:
    tracker = CourseTracker(boosted(learned()))
    tracker.line()
    drive(tracker, "straight", 2.0)
    drive(tracker, "left", 0.3)
    assert tracker.segment is None
    assert tracker.gains(Gains(boost=0.05)) == Gains(boost=0.05)
    drive(tracker, "straight", 1.0)
    drive(tracker, "right", 0.3)
    assert tracker.segment is None
    tracker.line()
    assert tracker.segment == 0


def test_a_straight_far_shorter_than_learned_loses_the_course() -> None:
    tracker = CourseTracker(learned())
    tracker.line()
    drive(tracker, "straight", 0.5)
    drive(tracker, "right", 0.3)
    assert tracker.segment is None


def test_a_brief_straight_between_turns_may_go_unseen() -> None:
    plan: list[tuple[Kind, float]] = [
        ("straight", 2.0),
        ("left", 1.0),
        ("straight", 0.3),
        ("right", 1.0),
        ("straight", 1.0),
    ]
    tracker = CourseTracker(learned(plan))
    tracker.line()
    drive(tracker, "straight", 2.0)
    drive(tracker, "left", 1.0)
    drive(tracker, "right", 0.3)
    assert tracker.segment == 3


def test_the_start_places_the_robot_once() -> None:
    tracker = CourseTracker(learned())
    assert tracker.segment is None
    tracker.start()
    assert tracker.segment == 0
    drive(tracker, "straight", 2.0)
    drive(tracker, "right", 0.3)
    tracker.start()
    assert tracker.segment == 1


def test_a_loss_leaves_the_course_until_the_line() -> None:
    tracker = CourseTracker(learned())
    tracker.line()
    tracker.lose()
    assert tracker.segment is None
    tracker.line()
    assert tracker.segment == 0


def test_a_saved_course_reads_back(tmp_path: Path) -> None:
    course = boosted(learned())
    path = tmp_path / "course.json"
    save_course(course, path)
    assert load_course(path) == course


@pytest.mark.parametrize(
    "text",
    [
        '{"segments": [{"kind": "uphill", "length": 0.3}]}',
        '{"segments": [{"kind": "straight", "length": 0.3, "brake": 2}]}',
        '{"segments": []}',
        "not json",
    ],
)
def test_a_bad_course_file_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "course.json"
    path.write_text(text)
    with pytest.raises(CourseError, match=r"course\.json"):
        load_course(path)
