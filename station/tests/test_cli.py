import itertools
import socket
import statistics
from pathlib import Path

import pytest
from fake_racer import RUN_PREFIX, FakeRacer

from jbot_racing_wire import (
    LOG_NAME,
    Drive,
    DriveRecord,
    FrameRecord,
    RunMeta,
    encode_record,
    frame_file,
)
from jbot_station.cli import describe_runs, main, racer_url


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.mark.parametrize(
    ("given", "url"),
    [
        ("jetbot.local", "ws://jetbot.local:8770/ws"),
        ("192.168.0.162:9000", "ws://192.168.0.162:9000/ws"),
        ("ws://192.168.0.162:8770/ws", "ws://192.168.0.162:8770/ws"),
    ],
)
def test_racer_url_expands_bare_hosts(given: str, url: str) -> None:
    assert racer_url(given) == url


@pytest.mark.parametrize("given", ["http://jetbot/ws", "jetbot:port", ":8770"])
def test_racer_url_refuses_what_is_not_a_racer(given: str) -> None:
    with pytest.raises(ValueError, match="not"):
        racer_url(given)


def test_status_prints_hello_and_state(
    racer: FakeRacer, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--racer", racer.url, "status"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "hello.name: fake" in lines
    assert "hello.command_timeout_s: 0.5" in lines
    assert "state.estopped: false" in lines
    assert "state.recording: none" in lines


def test_snap_saves_the_second_frame(
    racer: FakeRacer,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["--racer", racer.url, "snap"]) == 0
    saved = Path(capsys.readouterr().out.strip())
    assert saved.parent == Path("snaps")
    assert saved.read_bytes() == racer.sent_frames[1]


def test_snap_overhead_saves_the_phone_view(
    racer: FakeRacer, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "above.jpg"
    assert main(["--racer", racer.url, "snap", "--overhead", "--out", str(out)]) == 0
    assert out.read_bytes() == racer.sent_overhead[0]


def test_drive_sends_at_the_cadence_and_ends_stopped(
    racer: FakeRacer, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--racer", racer.url, "drive", "0.5", "0.4", "--seconds", "0.5"]) == 0
    times = [t for t, _ in racer.drives]
    commands = [command for _, command in racer.drives]
    assert commands[-1] == Drive(0.0, 0.0)
    assert set(commands[:-1]) == {Drive(0.5, 0.4)}
    assert 8 <= len(commands) - 1 <= 11
    gaps = [later - earlier for earlier, later in itertools.pairwise(times)]
    assert statistics.median(gaps) == pytest.approx(0.05, abs=0.01)
    assert max(gaps) < racer.hello.command_timeout_s
    assert capsys.readouterr().out == "applied: left 0.25, right 0.25 (max_duty 0.25)\n"


def test_drive_refuses_while_estopped(racer: FakeRacer, capsys: pytest.CaptureFixture[str]) -> None:
    racer.estopped = True
    assert main(["--racer", racer.url, "drive", "0.2", "0.2"]) == 1
    assert "e-stop is engaged" in capsys.readouterr().err
    assert all(command == Drive(0.0, 0.0) for _, command in racer.drives)


def test_record_start_prints_the_run_name(
    racer: FakeRacer, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--racer", racer.url, "record", "start", "lap"]) == 0
    assert capsys.readouterr().out == f"{RUN_PREFIX}lap\n"


def test_refused_request_fails_with_the_reason(
    racer: FakeRacer, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--racer", racer.url, "max-duty", "1.5"]) == 1
    assert capsys.readouterr().err == "jbot-station: max_duty must be in (0, 1]\n"


def test_unreachable_racer_fails_with_the_url(capsys: pytest.CaptureFixture[str]) -> None:
    port = closed_port()
    assert main(["--racer", f"127.0.0.1:{port}", "status"]) == 1
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert f"ws://127.0.0.1:{port}/ws" in err


def test_describe_runs_counts_frames(tmp_path: Path) -> None:
    run = tmp_path / f"{RUN_PREFIX}lap"
    run.mkdir()
    records = [
        RunMeta(run.name, "lap", 100.0, 320, 240, 30),
        FrameRecord(1, 100.1, frame_file(1)),
        DriveRecord(100.1, 0.2, 0.2),
        FrameRecord(2, 100.2, frame_file(2)),
    ]
    (run / LOG_NAME).write_text("".join(encode_record(record) + "\n" for record in records))
    (tmp_path / "not-a-run").mkdir()
    assert describe_runs(tmp_path) == [f"{run.name}: 2 frames"]
