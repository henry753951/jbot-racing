import asyncio

from websockets.asyncio.client import ClientConnection, connect

from jbot_racing_wire import (
    Error,
    Estop,
    ManualDrive,
    MapPose,
    PilotView,
    RunPreset,
    RunStatus,
    StartRun,
    StopRun,
    WheelCalibration,
    decode_racer,
)
from tests.test_server import eventually, racer, receive, send


async def statuses_until_final(connection: ClientConnection) -> list[RunStatus]:
    seen: list[RunStatus] = []
    async with asyncio.timeout(10):
        while True:
            status = await receive(connection, RunStatus)
            seen.append(status)
            if status.phase in ("finished", "failed", "stopped"):
                return seen


async def presets_after_hello(connection: ClientConnection) -> list[RunPreset]:
    presets: list[RunPreset] = []
    async with asyncio.timeout(2):
        await connection.recv()  # hello
        while isinstance(message := decode_racer(await connection.recv()), RunPreset):
            presets.append(message)
    return presets


async def test_a_client_gets_the_well_formed_presets_after_hello(tmp_path) -> None:
    async with racer(tmp_path) as r, connect(r.url) as phone:
        presets = await presets_after_hello(phone)
    assert [p.name for p in presets] == ["laps", "forever", "crash", "look", "wheels", "placing"]
    assert presets[2].mode == "course"


async def test_a_run_reports_its_laps_to_every_client_and_finishes(tmp_path) -> None:
    async with racer(tmp_path) as r, connect(r.url) as phone, connect(r.url) as dashboard:
        await send(phone, StartRun(preset="laps", laps=2, record=False))
        seen = await statuses_until_final(dashboard)
    assert seen[0].phase == "starting"
    assert [s.phase for s in seen][-1] == "finished"
    assert seen[-1].lap == 2
    assert len({s.run for s in seen}) == 1


async def test_a_late_client_gets_the_latest_status(tmp_path) -> None:
    async with racer(tmp_path) as r, connect(r.url) as phone:
        await send(phone, StartRun(preset="laps", laps=1, record=False))
        await statuses_until_final(phone)
        async with connect(r.url) as late:
            status = await receive(late, RunStatus)
    assert status.phase == "finished"


async def test_a_pilot_that_crashes_fails_the_run_with_its_last_error(tmp_path) -> None:
    async with racer(tmp_path) as r, connect(r.url) as phone:
        await send(phone, StartRun(preset="crash", laps=1, record=False))
        final = (await statuses_until_final(phone))[-1]
    assert final.phase == "failed"
    assert final.message == "jbot-track: no camera frame for 2 s"


async def test_stop_run_stops_the_pilot_and_the_motors(tmp_path) -> None:
    async with racer(tmp_path, command_timeout_s=5) as r, connect(r.url) as phone:
        await send(phone, StartRun(preset="forever", laps=1, record=False))
        await eventually(lambda: r.motors.left != 0)
        await send(phone, StopRun())
        final = (await statuses_until_final(phone))[-1]
        await eventually(lambda: (r.motors.left, r.motors.right) == (0.0, 0.0))
    assert final.phase == "stopped"
    assert final.message == "stopped on request"


async def test_the_estop_stops_a_run(tmp_path) -> None:
    async with racer(tmp_path, command_timeout_s=5) as r, connect(r.url) as phone:
        await send(phone, StartRun(preset="forever", laps=1, record=False))
        await eventually(lambda: r.motors.left != 0)
        await send(phone, Estop(engaged=True))
        final = (await statuses_until_final(phone))[-1]
    assert (final.phase, final.message) == ("stopped", "e-stop")


async def test_the_run_stops_when_the_phone_that_started_it_leaves(tmp_path) -> None:
    async with racer(tmp_path, command_timeout_s=5) as r, connect(r.url) as dashboard:
        async with connect(r.url) as phone:
            await send(phone, StartRun(preset="forever", laps=1, record=False))
            await eventually(lambda: r.motors.left != 0)
        final = (await statuses_until_final(dashboard))[-1]
    assert final.phase == "stopped"


async def test_one_run_at_a_time_and_no_stick_meanwhile(tmp_path) -> None:
    async with racer(tmp_path, command_timeout_s=5) as r, connect(r.url) as phone:
        await send(phone, StartRun(preset="forever", laps=1, record=False))
        await eventually(lambda: r.motors.left != 0)
        await send(phone, StartRun(preset="laps", laps=1, record=False))
        assert "already going" in (await receive(phone, Error)).message
        await send(phone, ManualDrive(0.5, 0.5))
        assert "stop it first" in (await receive(phone, Error)).message
        await send(phone, StopRun())


async def test_the_stick_places_the_robot_until_the_countdown(tmp_path) -> None:
    async with racer(tmp_path, command_timeout_s=5) as r, connect(r.url) as phone:
        await send(phone, StartRun(preset="placing", laps=1, record=False))
        while (await receive(phone, RunStatus)).phase != "placing":
            pass
        await send(phone, ManualDrive(0.5, 0.5))
        await eventually(lambda: r.motors.left != 0)
        while (await receive(phone, RunStatus)).phase != "countdown":
            pass
        await eventually(lambda: (r.motors.left, r.motors.right) == (0.0, 0.0))
        await send(phone, ManualDrive(0.5, 0.5))
        assert "stop it first" in (await receive(phone, Error)).message
        await send(phone, StopRun())


async def test_unknown_presets_and_zero_laps_are_refused(tmp_path) -> None:
    async with racer(tmp_path) as r, connect(r.url) as phone:
        await send(phone, StartRun(preset="nope", laps=1, record=False))
        assert "no preset" in (await receive(phone, Error)).message
        await send(phone, StartRun(preset="laps", laps=0, record=False))
        assert "at least 1" in (await receive(phone, Error)).message


async def test_a_run_cannot_start_while_estopped(tmp_path) -> None:
    async with racer(tmp_path) as r, connect(r.url) as phone:
        await send(phone, Estop(engaged=True))
        await send(phone, StartRun(preset="laps", laps=1, record=False))
        assert "e-stop" in (await receive(phone, Error)).message


async def test_map_poses_of_the_run_reach_every_client(tmp_path) -> None:
    async with racer(tmp_path) as r, connect(r.url) as phone, connect(r.url) as dashboard:
        await send(phone, StartRun(preset="laps", laps=2, record=False))
        first = await receive(dashboard, MapPose)
        second = await receive(dashboard, MapPose)
    # The fake pilot also sends a pose of another run between these; it never gets through.
    assert (first.s, second.s) == (1.0, 2.0)
    assert first.run == second.run != "another-run"


async def test_a_watching_run_shows_the_pilot_view_and_leaves_the_stick(tmp_path) -> None:
    async with racer(tmp_path) as r, connect(r.url) as phone:
        await send(phone, StartRun(preset="look", laps=1, record=False))
        view = await receive(phone, PilotView)
        await send(phone, ManualDrive(0.5, 0.5))
        await eventually(lambda: r.motors.left != 0)
        await send(phone, StopRun())
    assert view.curvature == 0.4


async def test_a_calibration_reaches_clients_and_late_ones_too(tmp_path) -> None:
    async with racer(tmp_path) as r, connect(r.url) as phone:
        await send(phone, StartRun(preset="wheels", laps=1, record=False))
        measured = await receive(phone, WheelCalibration)
        assert (await statuses_until_final(phone))[-1].phase == "finished"
        async with connect(r.url) as late:
            assert await receive(late, WheelCalibration) == measured
