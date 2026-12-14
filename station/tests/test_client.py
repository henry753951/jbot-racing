import socket
from contextlib import aclosing

import pytest
from fake_racer import FakeRacer

from jbot_racing_wire import Overhead, SetMaxDuty, Video
from jbot_station.client import RacerClient, RacerConnectionError, RacerError


async def skip_states(client: RacerClient, count: int) -> None:
    for _ in range(count):
        await client.next_state()


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def test_gives_hello_and_states(racer: FakeRacer) -> None:
    async with RacerClient(racer.url) as client:
        assert client.hello == racer.hello
        first = await client.next_state()
        second = await client.next_state()
    assert first.max_duty == 0.25
    assert second.t > first.t
    assert client.state is second


async def test_frames_turn_video_on_while_consumed(racer: FakeRacer) -> None:
    async with RacerClient(racer.url) as client:
        async with aclosing(client.frames()) as frames:
            first = await anext(frames)
            second = await anext(frames)
            assert racer.received == [Video(on=True)]
        assert second.seq == first.seq + 1
        assert second.jpeg in racer.sent_frames
        # The racer answers in order, so two states later it has handled Video(on=False).
        await skip_states(client, 2)
        assert racer.received[-1] == Video(on=False)
        sent = len(racer.sent_frames)
        await skip_states(client, 2)
        assert len(racer.sent_frames) == sent


async def test_overhead_pictures_come_apart_from_camera_frames(racer: FakeRacer) -> None:
    async with RacerClient(racer.url) as client:
        async with aclosing(client.overhead()) as pictures, aclosing(client.frames()) as frames:
            picture = await anext(pictures)
            frame = await anext(frames)
        assert picture.jpeg in racer.sent_overhead
        assert frame.jpeg in racer.sent_frames
        await skip_states(client, 2)
        assert Overhead(on=False) in racer.received


async def test_refusal_is_raised_to_the_caller(racer: FakeRacer) -> None:
    async with RacerClient(racer.url) as client:
        await client.send(SetMaxDuty(1.5))
        with pytest.raises(RacerError, match=r"^max_duty must be in \(0, 1\]$"):
            await skip_states(client, 5)
        assert (await client.next_state()).max_duty == 0.25


async def test_unreachable_racer_names_the_url() -> None:
    url = f"ws://127.0.0.1:{closed_port()}/ws"
    with pytest.raises(RacerConnectionError, match=url):
        async with RacerClient(url):
            pass
