import asyncio
import os
import stat
import sys
from pathlib import Path

import pytest

from jbot_racer.hardware import CameraError, GstCameraSettings, MultipartParser, open_gst_camera

JPEGS = [b"\xff\xd8first\r\n\r\n--frame\r\n\xff\xd9", b"\xff\xd8" + bytes(range(256)) * 3, b"x"]


def part(body: bytes) -> bytes:
    """One part as gst multipartmux writes it, footer included."""
    header = f"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(body)}\r\n\r\n"
    return header.encode() + body + b"\r\n"


STREAM = b"GST_ARGUS: Creating output stream\n" + b"".join(part(jpeg) for jpeg in JPEGS)


def feed_in_chunks(chunks: list[bytes]) -> list[bytes]:
    parser = MultipartParser()
    return [body for chunk in chunks for body in parser.feed(chunk)]


def test_parts_come_out_whole_however_the_stream_is_chunked() -> None:
    assert feed_in_chunks([STREAM]) == JPEGS
    assert feed_in_chunks([STREAM[i : i + 1] for i in range(len(STREAM))]) == JPEGS
    for split in range(1, len(STREAM)):
        assert feed_in_chunks([STREAM[:split], STREAM[split:]]) == JPEGS, split


def test_a_body_is_returned_only_once_complete() -> None:
    parser = MultipartParser()
    whole = part(JPEGS[1])

    assert parser.feed(whole[:-10]) == []
    assert parser.feed(whole[-10:]) == [JPEGS[1]]


def test_noise_between_parts_and_a_header_without_length_are_skipped() -> None:
    noisy = (
        b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
        + part(JPEGS[0])
        + b"CONSUMER: Producer has connected; continuing.\n"
        + b"content-length mentioned in prose\r\n\r\n"
        + part(JPEGS[2])
    )

    assert feed_in_chunks([noisy]) == [JPEGS[0], JPEGS[2]]


SETTINGS = GstCameraSettings(
    sensor_id=0, width=640, height=360, fps=30, flip_method=0, jpeg_quality=80
)


def fake_gst_launch(directory: Path, script: str) -> None:
    """Put a `gst-launch-1.0` on PATH that runs `script` with this Python. The script finds the
    frames pipe as `frames`, opened from the `fdsink fd=N` at the end of its command line."""
    executable = directory / "gst-launch-1.0"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import os, sys, time\n"
        "frames = os.fdopen(int(sys.argv[-1].removeprefix('fd=')), 'wb', buffering=0)\n"
        f"{script}\n"
    )
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)


async def test_frames_come_whole_despite_log_output_and_a_dead_pipeline_reports_its_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parts = [part(jpeg) for jpeg in JPEGS]
    fake_gst_launch(
        tmp_path,
        f"for part in {parts!r}:\n"
        "    frames.write(part[: len(part) // 2])\n"
        "    print('GST_ARGUS: Running with following settings', flush=True)\n"
        "    frames.write(part[len(part) // 2 :])\n"
        "    time.sleep(0.1)\n"
        "sys.stderr.write('Error generated. No cameras available\\n')\n"
        "sys.exit(255)",
    )
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    camera = await open_gst_camera(SETTINGS)
    try:
        frames = [await camera.read() for _ in JPEGS]
        with pytest.raises(CameraError, match=r"status 255:\n") as failure:
            await camera.read()
    finally:
        await camera.close()

    assert [frame.seq for frame in frames] == [1, 2, 3]
    assert [frame.jpeg for frame in frames] == JPEGS
    assert (camera.width, camera.height, camera.fps) == (640, 360, 30)
    log = str(failure.value).splitlines()[1:]
    assert log == [
        *["GST_ARGUS: Running with following settings"] * 3,
        "Error generated. No cameras available",
    ]


async def test_a_reader_that_fell_behind_gets_the_newest_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_gst_launch(
        tmp_path,
        f"frames.write({b''.join(part(jpeg) for jpeg in JPEGS)!r})\ntime.sleep(60)",
    )
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    camera = await open_gst_camera(SETTINGS)
    try:
        await asyncio.sleep(0.3)
        frame = await camera.read()
    finally:
        await camera.close()

    assert (frame.seq, frame.jpeg) == (len(JPEGS), JPEGS[-1])


async def test_close_stops_a_running_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_gst_launch(tmp_path, "import time\ntime.sleep(60)")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    camera = await open_gst_camera(SETTINGS)

    await camera.close()

    with pytest.raises(CameraError, match="exited"):
        await camera.read()


async def test_a_missing_gst_launch_is_a_camera_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "/nonexistent")

    with pytest.raises(CameraError, match=r"gst-launch-1\.0 not found"):
        await open_gst_camera(SETTINGS)
