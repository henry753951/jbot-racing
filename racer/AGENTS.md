# racer

`jbot-racer`: the one process on the JetBot. Owns the CSI camera, the motors
and every safety rule (command timeout, `max_duty`, e-stop latch), records
runs, speaks the wire protocol to development clients and serves the built
dashboard, all on one port. It must keep the robot safe with every client
gone. Python 3.12 managed by uv. Read the root `AGENTS.md` first.

## Modules

| Module                          | What                                                                    |
| ------------------------------- | ----------------------------------------------------------------------- |
| `src/jbot_racer/hardware/`      | `Camera` and `Motors` interfaces; `gst_camera.py` (CSI camera through a `gst-launch-1.0` child that writes frames to a pipe of their own, multipart parser), `motor_hat.py` (PCA9685 driver), `simulated.py` (simulated motors) |
| `src/jbot_racer/drive/`         | `DriveController`: `max_duty`, command timeout, e-stop latch, stop retry; `manual.py` the wheel calibration for sticks. No network |
| `src/jbot_racer/recorder.py`    | `Recorder`: runs on disk in the `jbot_racing_wire.runlog` format, written on one thread per run |
| `src/jbot_racer/correction.py`  | `CameraCorrection` (undistortion and pink-cast compensation from `../calibration/`), `CorrectedCamera` (a `Camera` that applies it on a worker thread) |
| `src/jbot_racer/static.py`      | `StaticFiles`: the built dashboard's files, path-checked, read off the event loop |
| `src/jbot_racer/server.py`      | `RacerServer`: the WebSocket at `/ws`, video fan-out, `State` at 10 Hz, phone samples into the recorder, runs from `StartRun` (presets after `Hello`, `RunStatus`, `MapPose`, `PilotView` and `WheelCalibration` passed on to every client, the latest calibration repeated after `Hello`, the stick allowed only during a `watch` run and while a run's phase is `placing`, stopped by `StopRun`, the e-stop or the starting client leaving), the dashboard through `process_request` |
| `src/jbot_racer/pilot.py`       | `PilotLauncher`: the onboard pilot (`../track`'s `jbot-track race`) as a child process, one at a time; its presets from `presets.json` |
| `src/jbot_racer/cli.py`         | Composition root and `jbot-racer` CLI; the only place that wires modules |
| `src/jbot_racer/sim/`           | Dev-only stand-ins: `SimulatedCamera` (Pillow)                          |

Dependency rule, enforced by import-linter (`uv run lint-imports`): `cli` on
top, then `server`, then `recorder`, `drive`, `static`, `correction` and `pilot` side by side, with
`hardware` at the bottom. `drive` and `hardware` never import `websockets` or
`server`: the safety rules must not depend on the network. Only `cli` imports
`sim`, and only in its `--sim` branch, because Pillow is a dev dependency that
is not on the robot. `sim` imports nothing from the racer but `hardware`.

## Use what exists

| Need                                        | Use                                                       |
| ------------------------------------------- | --------------------------------------------------------- |
| Messages, frames, run log records           | `jbot_racing_wire` (see `../wire/AGENTS.md`)              |
| Move the motors within the safety rules     | `DriveController.drive(left, right)`; never `Motors` directly |
| Drive from a person's stick, calibrated for this robot's wheels | `DriveController.drive_manual(left, right)`; the model is `drive/manual.py` (deadband 0.07; both wheels ramp together, rise 1.5/s, fall 4/s; a released stick coasts to a stop, the racer stepping it every `COAST_STEP_S`) |
| Stop now / e-stop                           | `DriveController.stop()`, `engage_estop()`, `release_estop()` |
| Know the duty the motors have               | `DriveController.applied`, or its `on_change(left, right)` |
| Camera frames                               | `await camera.read()` on a `Camera`; one reader, the server |
| Split a `multipartmux` byte stream          | `MultipartParser.feed(chunk)` in `hardware/gst_camera.py` |
| Start the onboard pilot for a client        | `StartRun` over the wire; in code `PilotLauncher.start(url, run, preset, laps, record)`. The pilot is an ordinary wire client, so the command timeout, `max_duty` and the e-stop hold for it too. `--pilot-dir` (default `../track`) says where it lives |
| Let a person soften the stick's wheel ramp  | `SetManualRise(per_s)` / `DriveController.set_manual_rise`; `RISE_RANGE` in `drive/manual.py` |
| Record a run                                | `Recorder.start(label, duty)`, `add_frame`, `add_drive`, `stop()` |
| Record a phone sample (`Imu`, `Pose`, `Marker`) | `Recorder.add_phone(phone_record(sample, time.time()))`; the server does this for every connection while recording and drops samples while idle, without an Error. Samples never reach the drive |
| Overhead pictures from a phone above the track | The server takes binary `OVHD` messages from any connection, restamps them with its own count and clock, records them with `Recorder.add_overhead` while recording and passes them on, newest only, to connections that sent `Overhead(on=True)` |
| Undistort or colour-correct a camera picture | `CameraCorrection.apply(bgr)`; `camera_matrix` is the corrected picture's pinhole matrix |
| Serve a file of the dashboard               | `StaticFiles.get(path)` in `static.py`                    |
| Motors in code and tests                    | `Motors`, `SimulatedMotors`, `MotorHat` in `hardware/`    |
| A camera on a laptop                        | `SimulatedCamera` in `sim/`, via `jbot-racer --sim`       |
| A camera in tests                           | `FakeCamera` in `tests/test_server.py` (no Pillow)        |
| The whole racer in tests                    | `racer(tmp_path, ...)` in `tests/test_server.py`, on a loopback port |
| Motors that refuse a stop, as on I2C errors | `StubbornMotors` in `tests/conftest.py`                   |
| Time-driven async tests that run instantly  | the `run_virtual` fixture in `tests/conftest.py`          |

## Run and test

- `just racer-dev` runs the racer with the simulated camera and motors at
  `http://localhost:8770/`. The dashboard is served from `--dashboard-dir`
  (default `../dashboard/dist`, relative to the working directory); without
  a build `/` answers 404 with a hint to run `just dashboard-build`, and
  everything else works. The start-up log says whether it was found.
- Runs go to `--runs-dir` (default `var/runs`, not in git).
- `just racer-check` runs ruff format, ruff check, pyright (strict on `src`),
  import-linter and pytest. The server tests run the real server on loopback
  sockets with `SimulatedMotors` and a fake camera; the drive tests run on a
  virtual clock.

## Platform constraint

The robot is aarch64 Ubuntu 18.04 (glibc 2.27). Every runtime dependency must
ship a wheel tagged `manylinux_2_27_aarch64` or older, or be pure Python.
numpy's current wheels carry both `manylinux_2_27` and `manylinux_2_28`; uv
cannot target 2.27, so check with 2.28 and then look at the wheel's tags:

```bash
uv pip install --dry-run --only-binary :all: --python-version 3.12 \
  --python-platform aarch64-manylinux_2_28 --target /tmp/jbot-dry ../wire . <deps>
```

Dev-only dependencies (Pillow for the simulated camera) are exempt. The camera
driver uses neither OpenCV nor `gi` to capture: neither has a wheel with
GStreamer for this platform, so it runs `gst-launch-1.0` and reads JPEG from a
pipe. OpenCV (headless wheel) only corrects the decoded frames.

## Camera

The capture matches jetbot 0.4.3's `Camera` (sensor mode 3, 816x616, scaled to
640x480), because the files in `../calibration/` were made through it on this
robot. Frames leave the racer undistorted and without the pink cast, so the
dashboard, the iPhone app and recorded runs all see the same picture. Changing
`--width`/`--height` away from 640x480 makes the racer refuse to start while
the calibration is there; move `--calibration-dir` to a missing folder to run
uncorrected. Verified on the robot: about 23 ms per frame on the Nano.

## Deploy

Verified on the course JetBot (Nano 4GB, JetPack 4.5): install, camera and
forward drive. The other containers on that robot, not only `jetbot_jupyter`,
may hold the camera: check `docker ps`.

1. Install uv on the robot: `curl -LsSf https://astral.sh/uv/install.sh | sh`.
   On glibc 2.27 the installer picks the static musl build of uv; that is
   expected. Check the Python it installs is a glibc one:
   `uv run --no-dev python -c "import platform; print(platform.libc_ver())"`.
2. From the repo root on your laptop: `just racer-deploy USER@HOST`. It
   rsyncs `wire/`, `racer/` and the built `dashboard/dist` to
   `~/jbot-racing/` and runs `uv sync --no-dev --locked`. `var/` on the robot
   is left alone.
3. Stop the `jetbot_jupyter` docker container
   (`sudo docker stop jetbot_jupyter`): it holds the camera and the motor
   board, and two processes on either fight.
4. I2C access: `sudo usermod -aG i2c $USER`, log in again, then
   `i2cdetect -y -r 1` must show `60`.
5. `just racer-install USER@HOST --max-duty 0.6` once: installs
   `deploy/jbot-racer.service` as a systemd user service, turns on lingering
   (`loginctl enable-linger`, no sudo needed) so it starts on boot without a
   login, and saves the options in `~/jbot-racing/racer.env`. It restarts 3 s
   after a crash. From then on `racer-deploy` restarts it on the new code,
   `racer-start HOST [OPTIONS]` restarts it (new options replace the saved
   ones), `racer-stop` stops it until the next start or boot, and
   `racer-log` follows `var/racer.log`. `jetbot_jupyter` comes back on boot
   too; the racer still gets the camera and the motor board as long as no
   notebook opens them.
6. `just racer-run USER@HOST` runs it in the foreground, stopping the service
   meanwhile; Ctrl+C stops it and the motors. Without `--sim` it exits with an error if the motor board does
   not answer, and with gst-launch's own error output if the camera pipeline
   fails (camera busy, no sensor). If a wheel turns the wrong way use
   `--invert-left`/`--invert-right`; `--left-motor`, `--right-motor`,
   `--i2c-bus` and `--motor-address` cover other wiring. `--sensor-id`,
   `--flip-method` (2 rotates 180°), `--width`, `--height`, `--fps` and
   `--jpeg-quality` shape the camera.
