import asyncio
from collections.abc import AsyncGenerator, Callable
from dataclasses import replace
from pathlib import Path

import cv2
import pytest
from cv2.typing import MatLike

from jbot_racing_wire import ClientMessage, Drive, Frame, Video
from jbot_track import pilot as pilot_module
from jbot_track.control import Gains, compensate
from jbot_track.course import Course, CourseLearner, CourseTracker
from jbot_track.pilot import (
    FRAME_TIMEOUT_S,
    HOLD_FRAMES,
    HOLD_PIVOT,
    HOLD_TURN,
    LOST_FRAMES,
    NO_DASH_FRAMES,
    Pilot,
    PilotError,
)

Frames = Callable[[str], MatLike]
FRAME_PERIOD_S = 1 / 30


def jpeg(image: MatLike) -> bytes:
    ok, data = cv2.imencode(".jpg", image)
    assert ok
    return data.tobytes()


class ScriptedRacer:
    """Stands in for `RacerClient`: serves `pictures` as frames at 30 fps, then the last one
    forever (or nothing, with `stall`), and keeps every message sent to it."""

    def __init__(self, pictures: list[bytes], stall: bool = False) -> None:
        self.pictures = pictures
        self.stall = stall
        self.sent: list[ClientMessage] = []

    async def send(self, message: ClientMessage) -> None:
        self.sent.append(message)

    async def frames(self) -> AsyncGenerator[Frame]:
        self.sent.append(Video(on=True))
        try:
            seq = 0
            while True:
                if seq >= len(self.pictures) and self.stall:
                    await asyncio.Event().wait()
                picture = self.pictures[min(seq, len(self.pictures) - 1)]
                yield Frame(seq, 0.0, picture)
                seq += 1
                await asyncio.sleep(FRAME_PERIOD_S)
        finally:
            self.sent.append(Video(on=False))

    @property
    def drives(self) -> list[Drive]:
        return [message for message in self.sent if isinstance(message, Drive)]


async def test_on_the_road_it_drives_forward_without_losses(frame: Frames) -> None:
    racer = ScriptedRacer([jpeg(frame("on_road"))])
    async with Pilot(racer) as pilot:
        run = await pilot.run(Gains(), seconds=0.5)
    summary = run.summary()
    assert summary.losses == 0
    assert summary.frames > 5
    assert summary.mean_drive > Gains().base
    assert racer.drives[-1] == Drive(0.0, 0.0)
    assert Video(on=False) in racer.sent


async def test_a_loss_backs_out_along_the_last_commands(frame: Frames) -> None:
    # Two pictures that vote differently, so the order of the replay shows; the straight one
    # last, as the hairpin's turn would be kept for HOLD_FRAMES on the island.
    road = [jpeg(frame("hairpin")), jpeg(frame("on_road"))] * 4
    racer = ScriptedRacer([*road, jpeg(frame("island_near"))])
    async with Pilot(racer) as pilot:
        run = await pilot.run(Gains(), seconds=3.0, undo=True)
    assert len(run.loss_times) >= 2
    # The island still looks like road until NO_DASH_FRAMES go by without dashes, so the
    # pilot drives onto it; each loss then backs out of everything since the previous one,
    # newest command first (all of it is shorter than UNDO_S). A run starts at rest, so its
    # first command may leave the wheels standing; replayed, that one is not backward.
    expected: list[tuple[float, float]] = []
    since = 0.0
    for lost_at in run.loss_times:
        segment = [(s.left, s.right) for s in run.steps if since <= s.t < lost_at]
        expected += [(-left, -right) for left, right in reversed(segment) if left > 0]
        since = lost_at
    assert len(expected) >= len(road) + NO_DASH_FRAMES - 1
    backward = [(drive.left, drive.right) for drive in racer.drives if drive.left < 0]
    assert backward == expected


async def test_without_undo_the_run_ends_at_the_loss(frame: Frames) -> None:
    racer = ScriptedRacer([jpeg(frame("island_deep"))])
    async with Pilot(racer) as pilot:
        run = await pilot.run(Gains(), seconds=10.0, undo=False)
    assert len(run.loss_times) == 1
    assert len(run.steps) == NO_DASH_FRAMES - 1
    assert run.seconds < (NO_DASH_FRAMES + LOST_FRAMES + 5) * FRAME_PERIOD_S + 1.0
    assert racer.drives[-LOST_FRAMES - 2 :] == [Drive(0.0, 0.0)] * (LOST_FRAMES + 2)


async def test_a_tight_turn_is_kept_while_the_dashes_are_out_of_view(frame: Frames) -> None:
    turn = [jpeg(frame("hairpin"))] * 5
    racer = ScriptedRacer([*turn, jpeg(frame("island_deep"))])
    async with Pilot(racer) as pilot:
        run = await pilot.run(Gains(), seconds=10.0, undo=False)
    assert len(run.loss_times) == 1
    assert len(run.steps) == len(turn) + HOLD_FRAMES - 1
    kept = run.steps[len(turn) - 1].curvature
    assert abs(kept) >= HOLD_TURN
    blind = [step.curvature for step in run.steps[len(turn) :]]
    assert all(curvature * kept > 0 and abs(curvature) >= abs(kept) for curvature in blind)
    assert abs(blind[-1]) == pytest.approx(max(abs(kept), HOLD_PIVOT), abs=0.01)
    assert min(run.steps[-1].left, run.steps[-1].right) == 0.0


async def test_a_silent_camera_stops_the_run(frame: Frames) -> None:
    racer = ScriptedRacer([jpeg(frame("on_road"))], stall=True)
    async with Pilot(racer) as pilot:
        with pytest.raises(PilotError, match="no camera frame"):
            await pilot.run(Gains(), seconds=FRAME_TIMEOUT_S + 2.0)
    assert racer.drives[-1] == Drive(0.0, 0.0)


async def test_snaps_show_the_vote_beside_the_frame(frame: Frames, tmp_path: Path) -> None:
    racer = ScriptedRacer([jpeg(frame("on_road"))])
    async with Pilot(racer, snaps=tmp_path) as pilot:
        await pilot.run(Gains(), seconds=0.7)
    snaps = sorted(await asyncio.to_thread(lambda: list(tmp_path.iterdir())))
    assert snaps
    snap = cv2.imread(str(snaps[0]))
    assert snap is not None
    assert snap.shape == (480, 640 + 640, 3)


async def test_it_counts_start_line_crossings_and_stops_after_the_laps(
    frame: Frames, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot_module, "MIN_LAP_S", 0.4)
    monkeypatch.setattr(pilot_module, "PAST_LINE_S", 0.1)
    road, line = jpeg(frame("on_road")), jpeg(frame("start_line"))
    # The line it starts on, then two laps of road, each ending at the line.
    lap = [road] * 18 + [line] * 3
    racer = ScriptedRacer([line] * 3 + lap + lap + [road] * 60)
    async with Pilot(racer) as pilot:
        run = await pilot.run(Gains(), seconds=5.0, laps=2)
    assert len(run.crossings) == 2
    assert 0.4 < run.crossings[0] < run.crossings[1] - 0.4
    assert run.seconds < run.crossings[1] + 0.5
    assert run.summary().crossings == run.crossings
    assert racer.drives[-1] == Drive(0.0, 0.0)


async def test_a_tight_turn_keeps_turning_when_the_dashes_leave_the_view(frame: Frames) -> None:
    hairpin, island = jpeg(frame("hairpin")), jpeg(frame("island_near"))
    racer = ScriptedRacer([hairpin] * 8 + [island] * (NO_DASH_FRAMES - 2))
    async with Pilot(racer) as pilot:
        run = await pilot.run(Gains(), seconds=0.45, undo=False)
    turning = [step for step in run.steps if step.raw_curvature > 1.0]
    held = [step for step in run.steps if step.best_dash < 0.03]
    assert turning
    assert held
    assert all(step.curvature >= turning[-1].curvature - 1e-9 for step in held)


async def test_it_learns_the_course_and_then_boosts_where_the_course_says(
    frame: Frames, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pilot_module, "MIN_LAP_S", 0.4)
    monkeypatch.setattr(pilot_module, "PAST_LINE_S", 0.1)
    road, turn, line = jpeg(frame("on_road")), jpeg(frame("hairpin")), jpeg(frame("start_line"))
    lap = [road] * 8 + [turn] * 10 + [road] * 8 + [line] * 3
    # It starts on the line; laps 2 and 3 run from one crossing to the next.
    pictures = [line] * 3 + lap * 3 + [road] * 30
    learner = CourseLearner()
    async with Pilot(ScriptedRacer(pictures)) as pilot:
        await pilot.run(Gains(), seconds=10.0, laps=3, course=learner)
    course = learner.course()
    assert [segment.kind for segment in course.segments] == ["straight", "right", "straight"]

    first, *rest = course.segments
    tracker = CourseTracker(Course((replace(first, boost=0.05), *rest)))
    async with Pilot(ScriptedRacer(pictures)) as pilot:
        run = await pilot.run(Gains(), seconds=10.0, laps=2, course=tracker)
    assert all(step.segment is not None for step in run.steps)
    assert {step.segment for step in run.steps} == {0, 1, 2}
    unboosted = compensate(Gains().base)
    assert any(step.segment == 0 and step.left > unboosted + 0.02 for step in run.steps)
    assert all(step.left <= unboosted + 1e-9 for step in run.steps if step.segment == 2)
