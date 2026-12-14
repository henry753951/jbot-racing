# Architecture

## Why one server on the robot

The race loop (camera frame in, wheel duty out) has to run on the JetBot: a
frame that travels over Wi-Fi to a laptop and back adds latency and a failure
mode the race cannot afford. So the robot runs one process, the racer, that
owns the camera and the motors. Everything else is a client of it and is only
there during development.

The final-project repository routes everything through a hub. This one does
not: there is one robot, one operator, and the hub's value (many peers,
retained state, discovery) does not pay for the extra hop here.

## The racer

```
camera ──> frames ──┬──> video to clients that asked for it
                    ├──> recorder (while recording)
                    └──> pilot (later: perception + controller) ──┐
clients ── drive / estop / max_duty ──────────────────────────────┴──> drive ──> motors
```

- `hardware/` holds the `Camera` and `Motors` interfaces and their real
  drivers. It imports nothing else from the project.
- `drive/` applies wheel duty within the safety rules. It never imports the
  network; it must behave the same with no client connected.
- `recorder` writes runs to disk in the run log format from `wire/`.
- `server` speaks the wire protocol and serves the built dashboard
  (`dashboard/dist`) as static files. It is the only module that touches the
  network.
- `sim/` holds the simulated camera and motors. It is a development
  dependency and never ships to the robot.

## The platform

The course JetBot is a Jetson Nano on Ubuntu 18.04 (aarch64, glibc 2.27) whose
system Python is 3.6. The racer runs on a uv-managed Python 3.12 instead, so:

- Every runtime dependency must ship a wheel tagged `manylinux_2_27_aarch64`
  or older, or be pure Python. numpy and opencv-python-headless do.
- OpenCV wheels have no GStreamer, so the camera driver does not capture with
  OpenCV. It starts `gst-launch-1.0` with `nvarguscamerasrc`, lets the
  pipeline encode JPEG, and reads the frames from a pipe of their own.
- The course image runs docker containers (`jetbot_jupyter`, and on the
  course robot also a navigation dashboard and a bridge) that may hold the
  camera and the motor board. Stop them (`docker stop`) before starting the
  racer; two processes on either device fight.
- TensorRT is bound to the system Python 3.6. How the on-robot model runs
  (a 3.6 sidecar process, or ONNX Runtime in 3.12) is undecided until the
  perception model exists.

## The camera picture

The racer reads the sensor exactly as jetbot 0.4.3's `Camera` does (sensor
mode 3, full field of view, 816x616 scaled to 640x480), because the
calibration in `calibration/` was made through that library on this robot.
Before a frame leaves the racer it is undistorted (OpenCV pinhole model,
cropped so every pixel is valid) and the sensor's pink cast is taken out
(a radial gain model fitted on a white board). Every client and every
recorded run sees the same corrected picture, whose pinhole matrix is the
calibrated one with no distortion. About 23 ms per frame on the Nano.

## Following the road

The poster is a closed road: white, bordered by green bands, with a black
dashed centre line; inside each U-turn there is a white island between green
bands that looks like road but has no dashes. Six ArUco markers
(DICT_4X4_50) sit at the corners and at the finish line.

`track/` follows it. The camera's pose over the floor was measured from the
markers (35.0° below horizontal, no roll, 0.90 marker sides above the floor),
which gives a bird's-eye view in marker-side units. In that view the pilot
scores 61 candidate arcs from the robot: clearance from the green bands, the
dashes they pass near, and how far they stay in sight, and steers along the
best. No dashes near the chosen arc for a third of a second means the robot
has entered an island or left the road: it stops and backs out along the
commands it just sent. Speed drops with curvature, so straights run fast and
U-turns slowly. `docs/handoff.md` has the numbers.

For now the pilot runs on the laptop and drives the racer over the wire; it
belongs in the racer (rule 6 in `AGENTS.md`).

## The wire

One WebSocket at `ws://ROBOT:8770/ws`; the same port serves the dashboard at
`/`. Text messages are JSON objects with a `type`; binary messages are camera
frames, or overhead pictures, which start with the bytes `OVHD`. `wire/` is the definition; this is the overview.

| Direction        | Message        | Meaning                                                          |
| ---------------- | -------------- | ---------------------------------------------------------------- |
| client to racer  | `drive`        | Wheel duty, left and right, in [-1, 1]. Resend before the timeout |
| client to racer  | `manual_drive` | A person's stick, per wheel; the racer adds the wheel calibration (deadband, both wheels ramped together), then drives |
| client to racer  | `estop`        | Engage or release the e-stop latch                               |
| client to racer  | `set_max_duty` | Change the duty limit                                            |
| client to racer  | `record`       | Start or stop a run, with a label                                |
| client to racer  | `video`        | Start or stop receiving camera frames on this connection         |
| client to racer  | `overhead`     | Start or stop receiving overhead pictures on this connection     |
| phone to racer   | `imu`          | 50 Hz IMU sample: rotation rate, acceleration, gravity           |
| phone to racer   | `pose`         | 30 Hz phone pose in its ARKit world frame, with tracking state   |
| phone to racer   | `marker`       | A printed code the phone sees: payload and corners, same frame   |
| phone to racer   | binary `OVHD`  | A picture from a phone above the track: its count, its clock, JPEG |
| racer to client  | `hello`        | Once on connect: robot name, camera format, command timeout      |
| racer to client  | `state`        | 10 Hz: applied duty, e-stop, max duty, recording, camera fps     |
| racer to client  | `error`        | A request the racer refused, and why                             |
| racer to client  | binary         | Frame: sequence number, capture time, JPEG                       |
| racer to client  | binary `OVHD`  | Overhead picture: the racer's count, arrival time, JPEG           |

Commands are raw wheel duty, not a twist: the wheels are uncalibrated until
system identification has run, and the raw command is what a training run
needs to record.

## Phone sensors

The phone rides on the robot and reports three things, each stamped with the
phone's clock: raw IMU, its ARKit pose (ARKit already fuses the camera with
the IMU), and the printed codes it sees with their corners on the floor. The
pose and the codes share ARKit's world frame, whose origin is wherever the
session started. The racer only records them, with its own clock beside the
phone's. Turning them into something useful happens off the robot: the codes
tie ARKit's frame to the poster once the poster's layout is known, and the
pose then gives the robot's speed and turn rate for wheel calibration.

The poster's markers turned out to be ArUco (DICT_4X4_50), which Apple's
Vision framework does not detect, so the app's marker reports do not see
them yet; the robot's own camera reads them with OpenCV. Not built yet: the
alignment to the poster, and any use of the phone's samples in the driving
loop.

## Runs

A run is a directory: `log.jsonl` plus `frames/NNNNNN.jpg` and
`overhead/NNNNNN.jpg`. The log's first record is the run's metadata; after it
come one record per frame, one per overhead picture (with the phone's clock
too), one per change of applied duty and one per phone sample, each with the robot's clock. The duty in the log is
what the motors got after the safety rules, not what a client asked for.
`wire/` defines the records and reads a run back.

## Safety

The drive stops the motors when no command arrives within the command
timeout, when the e-stop engages, when the client that was driving
disconnects, and when the process exits. Every duty is clamped to `max_duty`.
The e-stop is a latch: anyone can engage it and nothing moves until it is
released.
