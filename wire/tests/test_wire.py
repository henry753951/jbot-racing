from pathlib import Path

import pytest

from jbot_racing_wire import (
    LOG_NAME,
    Drive,
    DriveRecord,
    Frame,
    FrameRecord,
    Imu,
    ImuRecord,
    ManualDrive,
    MapPose,
    Marker,
    Overhead,
    OverheadRecord,
    PilotView,
    Pose,
    RunMeta,
    RunPreset,
    RunStatus,
    SetManualRise,
    StartRun,
    State,
    StopRun,
    WheelCalibration,
    WireError,
    decode_client,
    decode_frame,
    decode_overhead,
    decode_racer,
    encode_client,
    encode_frame,
    encode_overhead,
    encode_racer,
    encode_record,
    frame_file,
    is_overhead,
    overhead_file,
    phone_record,
    read_run,
)


def test_client_message_round_trips() -> None:
    assert decode_client(encode_client(Drive(0.25, -0.5))) == Drive(0.25, -0.5)


def test_manual_drive_is_its_own_message() -> None:
    assert encode_client(ManualDrive(0.25, -0.5)) == (
        '{"type":"manual_drive","left":0.25,"right":-0.5}'
    )
    assert decode_client(encode_client(ManualDrive(0.25, -0.5))) == ManualDrive(0.25, -0.5)


def test_racer_message_round_trips_with_optional_field() -> None:
    idle = State(1.5, 0.0, 0.0, False, 0.3, None, 0, 29.7)
    recording = State(1.5, 0.1, 0.1, False, 0.3, "20261215-101500-lap", 12, 29.7)
    assert decode_racer(encode_racer(idle)) == idle
    assert decode_racer(encode_racer(recording)) == recording


def test_whole_number_duty_is_a_float() -> None:
    message = decode_client('{"type":"drive","left":1,"right":0}')
    assert message == Drive(1.0, 0.0)
    assert isinstance(message, Drive)
    assert isinstance(message.left, float)


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[1, 2]",
        '{"left":0.1,"right":0.1}',
        '{"type":"state","t":0}',
        '{"type":"drive","left":0.1}',
        '{"type":"drive","left":0.1,"right":0.1,"extra":1}',
        '{"type":"drive","left":"0.1","right":0.1}',
        '{"type":"drive","left":true,"right":0.1}',
        '{"type":"drive","left":NaN,"right":0.1}',
        '{"type":"drive","left":Infinity,"right":0.1}',
        '{"type":"estop","engaged":1}',
    ],
)
def test_malformed_client_message_is_refused(text: str) -> None:
    with pytest.raises(WireError):
        decode_client(text)


def test_frame_round_trips() -> None:
    frame = Frame(seq=7, t=1765764000.125, jpeg=b"\xff\xd8jpeg\xff\xd9")
    assert decode_frame(encode_frame(frame)) == frame


def test_frame_without_a_picture_is_refused() -> None:
    with pytest.raises(WireError):
        decode_frame(encode_frame(Frame(1, 0.0, b"")))


def _write_log(run_dir: Path, text: str) -> None:
    (run_dir / LOG_NAME).write_text(text)


def test_run_reads_back_in_order(tmp_path: Path) -> None:
    records = [
        RunMeta("20261215-101500-lap", "lap", 100.0, 640, 360, 30),
        DriveRecord(100.0, 0.0, 0.0),
        FrameRecord(1, 100.03, frame_file(1)),
        OverheadRecord(100.04, 99.98, 0, overhead_file(0)),
        DriveRecord(100.05, 0.2, 0.2),
    ]
    _write_log(tmp_path, "".join(encode_record(record) + "\n" for record in records))
    assert list(read_run(tmp_path)) == records
    assert frame_file(1) == "frames/000001.jpg"
    assert overhead_file(0) == "overhead/000000.jpg"


def test_run_cut_off_mid_line_reads_up_to_the_cut(tmp_path: Path) -> None:
    first = DriveRecord(100.0, 0.0, 0.0)
    _write_log(tmp_path, encode_record(first) + "\n" + encode_record(first)[:10])
    assert list(read_run(tmp_path)) == [first]


def test_corrupt_line_inside_a_run_is_an_error(tmp_path: Path) -> None:
    _write_log(tmp_path, "garbage\n" + encode_record(DriveRecord(1.0, 0.0, 0.0)) + "\n")
    with pytest.raises(WireError):
        list(read_run(tmp_path))


def test_phone_samples_round_trip() -> None:
    samples = [
        Imu(5.0, 0.1, 0.2, 0.3, 1.0, 2.0, 3.0, 0.0, -9.8, 0.0),
        Pose(5.0, 1.0, 0.1, -2.0, 0.0, 0.0, 0.0, 1.0, "normal"),
        Marker(5.0, "A1", "datamatrix", *[float(n) for n in range(12)]),
    ]
    for sample in samples:
        assert decode_client(encode_client(sample)) == sample


def test_phone_record_keeps_both_clocks(tmp_path: Path) -> None:
    sample = Imu(5.0, 0.1, 0.2, 0.3, 1.0, 2.0, 3.0, 0.0, -9.8, 0.0)
    record = phone_record(sample, received_t=100.5)
    assert record == ImuRecord(100.5, 5.0, 0.1, 0.2, 0.3, 1.0, 2.0, 3.0, 0.0, -9.8, 0.0)
    _write_log(tmp_path, encode_record(record) + "\n")
    assert list(read_run(tmp_path)) == [record]


def test_run_control_round_trips() -> None:
    start = StartRun(preset="follow-h15", laps=2, record=True)
    assert encode_client(start) == (
        '{"type":"start_run","preset":"follow-h15","laps":2,"record":true}'
    )
    assert decode_client(encode_client(start)) == start
    assert encode_client(StopRun()) == '{"type":"stop_run"}'
    assert decode_client('{"type":"stop_run"}') == StopRun()


def test_run_status_goes_both_ways() -> None:
    status = RunStatus(
        run="r1",
        preset="follow-h15",
        phase="running",
        message="",
        laps=2,
        lap=1,
        losses=0,
        elapsed_s=21.5,
        last_lap_s=19.2,
        best_lap_s=19.2,
        start_line=False,
        curvature=-0.8,
        quality=0.9,
    )
    assert decode_client(encode_client(status)) == status
    assert decode_racer(encode_racer(status)) == status


def test_run_preset_round_trips() -> None:
    preset = RunPreset(name="follow-h15", mode="follow", description="zero losses")
    assert decode_racer(encode_racer(preset)) == preset


def test_manual_rise_has_one_field() -> None:
    assert encode_client(SetManualRise(1.5)) == '{"type":"set_manual_rise","per_s":1.5}'
    assert decode_client(encode_client(SetManualRise(3.0))) == SetManualRise(3.0)


def test_map_pose_goes_both_ways() -> None:
    pose = MapPose(run="r", x=750.0, y=694.3, heading=0.1, s=3.2, fit=1.8)
    assert decode_client(encode_client(pose)) == pose
    assert decode_racer(encode_racer(pose)) == pose


def test_pilot_view_and_wheel_calibration_go_both_ways() -> None:
    view = PilotView(
        run="r",
        curvature=0.4,
        quality=1.7,
        dash=0.6,
        start_line=False,
        left=0.2,
        right=0.1,
        look=2.0,
        scores="0.1,0.2",
        cells=".g d",
        cells_wide=2,
        cells_deep=2,
        x_min=-2.0,
        x_max=2.0,
        z_min=0.3,
        z_max=3.3,
    )
    wheels = WheelCalibration(
        run="r", left_deadband=0.09, right_deadband=0.1, forward=21.0, turn=13.0, t=1.0
    )
    for message in (view, wheels):
        assert decode_client(encode_client(message)) == message
        assert decode_racer(encode_racer(message)) == message


def test_overhead_pictures_are_asked_for_like_video() -> None:
    assert decode_client(encode_client(Overhead(on=True))) == Overhead(on=True)


def test_an_overhead_picture_round_trips_and_is_told_from_a_camera_frame() -> None:
    picture = Frame(seq=7, t=1797248000.25, jpeg=b"\xff\xd8overhead")
    data = encode_overhead(picture)
    assert is_overhead(data)
    assert not is_overhead(encode_frame(picture))
    assert decode_overhead(data) == picture


def test_a_camera_frame_is_not_decoded_as_an_overhead_picture() -> None:
    with pytest.raises(WireError):
        decode_overhead(encode_frame(Frame(seq=1, t=1.0, jpeg=b"\xff\xd8")))
