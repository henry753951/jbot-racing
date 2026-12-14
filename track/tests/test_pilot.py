import asyncio
from collections.abc import AsyncGenerator, Callable
from pathlib import Path

import cv2
import pytest
from cv2.typing import MatLike

from jbot_racing_wire import ClientMessage, Drive, Frame, Video
from jbot_track.control import Gains
from jbot_track.pilot import FRAME_TIMEOUT_S, LOST_FRAMES, NO_DASH_FRAMES, Pilot, PilotError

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
    # Two pictures that vote differently, so the order of the replay shows.
    road = [jpeg(frame("on_road")), jpeg(frame("hairpin"))] * 4
    racer = ScriptedRacer([*road, jpeg(frame("island_near"))])
    async with Pilot(racer) as pilot:
        run = await pilot.run(Gains(), seconds=3.0, undo=True)
    assert len(run.loss_times) >= 2
    # The island still looks like road until NO_DASH_FRAMES go by without dashes, so the
    # pilot drives onto it; each loss then backs out of everything since the previous one,
    # newest command first (all of it is shorter than UNDO_S).
    expected: list[tuple[float, float]] = []
    since = 0.0
    for lost_at in run.loss_times:
        segment = [(s.left, s.right) for s in run.steps if since <= s.t < lost_at]
        expected += [(-left, -right) for left, right in reversed(segment)]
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
