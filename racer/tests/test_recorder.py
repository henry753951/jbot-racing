import re
from pathlib import Path

import pytest

from jbot_racer.recorder import Recorder, RecordingError
from jbot_racing_wire import (
    DriveRecord,
    Frame,
    FrameRecord,
    Imu,
    ImuRecord,
    Pose,
    PoseRecord,
    RunMeta,
    phone_record,
    read_run,
)


def recorder(runs_dir: Path) -> Recorder:
    return Recorder(runs_dir, camera_width=640, camera_height=360, camera_fps=30)


async def test_a_run_reads_back_with_its_frames_and_duty_changes(tmp_path: Path) -> None:
    runs = recorder(tmp_path / "runs")
    jpegs = [b"\xff\xd8one\xff\xd9", b"\xff\xd8" + bytes(range(256)) + b"\xff\xd9"]

    name = await runs.start("lap_1", (0.1, 0.2))
    runs.add_frame(Frame(7, 100.0, jpegs[0]))
    runs.add_drive(0.3, 0.3)
    runs.add_frame(Frame(8, 100.1, jpegs[1]))
    assert (runs.name, runs.frames) == (name, 2)
    assert await runs.stop() == name

    assert re.fullmatch(r"\d{8}-\d{6}-lap_1", name)
    assert (runs.name, runs.frames) == (None, 0)
    records = list(read_run(tmp_path / "runs" / name))
    meta, first_duty, frame_7, duty, frame_8 = records
    assert isinstance(meta, RunMeta)
    assert (meta.name, meta.label, meta.camera_width, meta.camera_height, meta.camera_fps) == (
        name,
        "lap_1",
        640,
        360,
        30,
    )
    assert first_duty == DriveRecord(meta.started_t, 0.1, 0.2)
    assert frame_7 == FrameRecord(7, 100.0, "frames/000007.jpg")
    assert isinstance(duty, DriveRecord)
    assert (duty.left, duty.right) == (0.3, 0.3)
    assert frame_8 == FrameRecord(8, 100.1, "frames/000008.jpg")
    run_dir = tmp_path / "runs" / name
    assert (run_dir / "frames/000007.jpg").read_bytes() == jpegs[0]
    assert (run_dir / "frames/000008.jpg").read_bytes() == jpegs[1]


async def test_nothing_is_recorded_between_runs(tmp_path: Path) -> None:
    runs = recorder(tmp_path)
    runs.add_frame(Frame(1, 1.0, b"jpeg"))
    runs.add_drive(0.1, 0.1)

    name = await runs.start("empty", (0.0, 0.0))
    await runs.stop()
    runs.add_frame(Frame(2, 2.0, b"jpeg"))

    assert len(list(read_run(tmp_path / name))) == 2
    assert list((tmp_path / name / "frames").iterdir()) == []


@pytest.mark.parametrize("label", ["", "Lap", "a b", "../up", "x" * 41, "lap!"])
async def test_labels_outside_the_pattern_are_refused(tmp_path: Path, label: str) -> None:
    runs = recorder(tmp_path / "runs")

    with pytest.raises(RecordingError, match="label"):
        await runs.start(label, (0.0, 0.0))

    assert runs.name is None
    assert not (tmp_path / "runs").exists()


async def test_one_run_at_a_time_and_stop_needs_a_run(tmp_path: Path) -> None:
    runs = recorder(tmp_path)
    with pytest.raises(RecordingError, match="not recording"):
        await runs.stop()

    name = await runs.start("a", (0.0, 0.0))
    with pytest.raises(RecordingError, match="already recording"):
        await runs.start("b", (0.0, 0.0))
    assert runs.name == name
    await runs.stop()


async def test_a_run_that_cannot_be_created_is_refused(tmp_path: Path) -> None:
    (tmp_path / "runs").write_text("a file where the runs directory should be")
    runs = recorder(tmp_path / "runs")

    with pytest.raises(RecordingError, match="cannot create run"):
        await runs.start("lap", (0.0, 0.0))

    assert runs.name is None


async def test_phone_samples_are_recorded_in_arrival_order_with_both_clocks(
    tmp_path: Path,
) -> None:
    runs = recorder(tmp_path)
    imu = Imu(50.0, 0.1, 0.2, 0.3, 0.0, 0.0, 0.1, 0.0, -9.81, 0.0)
    pose = Pose(50.01, 1.0, 0.1, -2.0, 0.0, 0.0, 0.0, 1.0, "normal")
    runs.add_phone(phone_record(imu, 99.0))

    name = await runs.start("phone", (0.0, 0.0))
    runs.add_phone(phone_record(pose, 100.02))
    runs.add_frame(Frame(1, 100.03, b"jpeg"))
    runs.add_phone(phone_record(imu, 100.04))
    await runs.stop()
    runs.add_phone(phone_record(pose, 101.0))

    records = list(read_run(tmp_path / name))[2:]
    assert records == [
        PoseRecord(100.02, 50.01, 1.0, 0.1, -2.0, 0.0, 0.0, 0.0, 1.0, "normal"),
        FrameRecord(1, 100.03, "frames/000001.jpg"),
        ImuRecord(100.04, 50.0, 0.1, 0.2, 0.3, 0.0, 0.0, 0.1, 0.0, -9.81, 0.0),
    ]
