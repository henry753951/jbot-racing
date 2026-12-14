"""`jbot-racer`: the composition root and the only place that picks the camera and motors."""

import argparse
import asyncio
import contextlib
import logging
import signal
import socket
from contextlib import ExitStack
from pathlib import Path

from jbot_racer.correction import CameraCorrection, CorrectedCamera, load_correction
from jbot_racer.drive import DEFAULT_COMMAND_TIMEOUT_S, DEFAULT_MAX_DUTY, DriveController
from jbot_racer.hardware import (
    Camera,
    CameraError,
    GstCameraSettings,
    MotorHatWiring,
    Motors,
    SimulatedMotors,
    open_gst_camera,
    open_motor_hat,
)
from jbot_racer.pilot import PilotLauncher
from jbot_racer.recorder import Recorder
from jbot_racer.server import RacerServer
from jbot_racer.static import StaticFiles
from jbot_racing_wire import DEFAULT_PORT

log = logging.getLogger("jbot_racer")


def _load_correction(directory: Path) -> CameraCorrection | None:
    if not directory.is_dir():
        log.warning("no %s; camera frames are not undistorted", directory.resolve())
        return None
    log.info("correcting the camera with the calibration in %s", directory.resolve())
    return load_correction(directory)


async def _open_camera(args: argparse.Namespace, correction: CameraCorrection | None) -> Camera:
    if args.sim:
        # Here, not at the top: sim needs Pillow, a dev dependency the robot does not have.
        from jbot_racer.sim import SimulatedCamera

        return SimulatedCamera(args.width, args.height, args.fps)
    camera = await open_gst_camera(
        GstCameraSettings(
            sensor_id=args.sensor_id,
            width=args.width,
            height=args.height,
            fps=args.fps,
            flip_method=args.flip_method,
            jpeg_quality=args.jpeg_quality,
        )
    )
    if correction is None:
        return camera
    try:
        return CorrectedCamera(camera, correction, args.jpeg_quality)
    except ValueError:
        await camera.close()
        raise


async def _serve(
    args: argparse.Namespace, motors: Motors, correction: CameraCorrection | None
) -> None:
    main = asyncio.current_task()
    assert main is not None
    # A service manager stops the racer with SIGTERM; end like Ctrl+C so the motors stop.
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, main.cancel)
    camera = await _open_camera(args, correction)
    try:
        recorder = Recorder(
            args.runs_dir,
            camera_width=camera.width,
            camera_height=camera.height,
            camera_fps=camera.fps,
        )
        dashboard = StaticFiles(args.dashboard_dir)
        if dashboard.found():
            log.info("serving the dashboard from %s", dashboard.directory.resolve())
        else:
            log.warning(
                "no dashboard in %s; run `just dashboard-build`. The racer works without it",
                dashboard.directory.resolve(),
            )
        drive = DriveController(
            motors,
            recorder.add_drive,
            max_duty=args.max_duty,
            command_timeout_s=args.command_timeout,
        )
        try:
            async with RacerServer(
                name=args.name,
                camera=camera,
                drive=drive,
                recorder=recorder,
                pilot=PilotLauncher(
                    [str(args.pilot_dir / ".venv/bin/jbot-track")],
                    args.pilot_dir / "presets.json",
                ),
                dashboard=dashboard,
                host=args.host,
                port=args.port,
            ) as server:
                shown_host = socket.gethostname() if args.host in ("", "0.0.0.0") else args.host
                log.info("dashboard at http://%s:%d/", shown_host, server.port)
                await server.wait()
        finally:
            drive.close()
    finally:
        await camera.close()


def main() -> None:
    wiring = MotorHatWiring()
    parser = argparse.ArgumentParser(
        prog="jbot-racer",
        description="Run the racer: camera, motors, wire protocol and dashboard on one port.",
    )
    parser.add_argument("--sim", action="store_true", help="simulated camera and motors")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--name",
        default=socket.gethostname().split(".")[0],
        help="this robot's name, sent to clients (default: %(default)s)",
    )
    parser.add_argument("--max-duty", type=float, default=DEFAULT_MAX_DUTY)
    parser.add_argument(
        "--command-timeout",
        type=float,
        default=DEFAULT_COMMAND_TIMEOUT_S,
        help="seconds without a drive command before the motors stop (default: %(default)s)",
    )
    parser.add_argument("--runs-dir", type=Path, default=Path("var/runs"))
    parser.add_argument(
        "--dashboard-dir",
        type=Path,
        default=Path("../dashboard/dist"),
        help="the built dashboard, served at / (default: %(default)s)",
    )
    parser.add_argument(
        "--pilot-dir",
        type=Path,
        default=Path("../track"),
        help="the track package with its .venv and presets.json; StartRun runs its "
        "jbot-track race (default: %(default)s)",
    )
    camera = parser.add_argument_group("camera (ignored with --sim except size and rate)")
    camera.add_argument("--sensor-id", type=int, default=0)
    camera.add_argument("--width", type=int, default=640)
    camera.add_argument("--height", type=int, default=480)
    camera.add_argument("--fps", type=int, default=30)
    camera.add_argument(
        "--flip-method", type=int, default=0, help="nvvidconv flip-method; 2 rotates 180°"
    )
    camera.add_argument("--jpeg-quality", type=int, default=80)
    camera.add_argument(
        "--calibration-dir",
        type=Path,
        default=Path("../calibration"),
        help="camera-intrinsics.json and camera-tint.json for this camera at --width x "
        "--height; frames go out undistorted and without the pink cast (default: %(default)s)",
    )
    motor_board = parser.add_argument_group("motor board (ignored with --sim)")
    motor_board.add_argument("--i2c-bus", type=int, default=wiring.bus)
    motor_board.add_argument(
        "--motor-address", type=lambda text: int(text, 0), default=wiring.address
    )
    motor_board.add_argument(
        "--left-motor", type=int, choices=range(1, 5), default=wiring.left_motor
    )
    motor_board.add_argument(
        "--right-motor", type=int, choices=range(1, 5), default=wiring.right_motor
    )
    motor_board.add_argument("--invert-left", action="store_true")
    motor_board.add_argument("--invert-right", action="store_true")
    args = parser.parse_args()
    if not 0 < args.max_duty <= 1:
        parser.error("--max-duty must be in (0, 1]")
    if not args.command_timeout > 0:
        parser.error("--command-timeout must be positive")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    correction = None
    if not args.sim:
        try:
            correction = _load_correction(args.calibration_dir)
        except (OSError, ValueError, KeyError) as error:
            parser.exit(1, f"jbot-racer: bad calibration in {args.calibration_dir}: {error}\n")
    with ExitStack() as stack:
        if args.sim:
            motors: Motors = SimulatedMotors()
        else:
            wiring = MotorHatWiring(
                bus=args.i2c_bus,
                address=args.motor_address,
                left_motor=args.left_motor,
                right_motor=args.right_motor,
                left_inverted=args.invert_left,
                right_inverted=args.invert_right,
            )
            try:
                motors = stack.enter_context(open_motor_hat(wiring))
            except OSError as error:
                parser.exit(
                    1,
                    f"jbot-racer: cannot reach the motor board at 0x{wiring.address:02x} on "
                    f"/dev/i2c-{wiring.bus}: {error}\nCheck that this user may open the bus "
                    "(i2c group), the board is powered and the jetbot_jupyter container is "
                    "stopped, or run with --sim.\n",
                )
        try:
            with contextlib.suppress(KeyboardInterrupt, asyncio.CancelledError):
                asyncio.run(_serve(args, motors, correction))
        except CameraError as error:
            parser.exit(1, f"jbot-racer: the camera failed: {error}\n")
