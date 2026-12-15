# track

`jbot-track`: road following on the poster, run from the laptop. It takes the
racer's corrected camera frames over the WebSocket (through `jbot-station`'s
`RacerClient`), finds the road by voting on arcs in a bird's-eye view, and
sends one `Drive` per frame. The `jbot-track` CLI follows the road for a while
or searches the gains on the real track. Python 3.12, uv. Read the root
`AGENTS.md` first.

This is the working prototype of the race loop, packaged. It is a development
tool (root rule 6): the race needs the loop on the robot, which is the next
step (see "Known limits").

## Modules

| Module                         | What                                                                     |
| ------------------------------ | ------------------------------------------------------------------------ |
| `src/jbot_track/ground.py`     | Camera-to-ground geometry: `CAMERA_MATRIX`, `PITCH_DEG`, `HEIGHT`, `ground_to_image`, `image_to_ground`, `BirdsEye` (homography, warp, ground to pixels) |
| `src/jbot_track/perception.py` | `ground_view`, `green_mask`, `dash_mask`, `ArcVoter` and its `Vote`, `draw_vote` (debug overlay), `CURVATURES`, `VIEW` |
| `src/jbot_track/control.py`    | `Gains`, `DEADBAND`, `compensate`, `base_minus_law` (law 0), `kinematic_law` (law 1), `command_for` |
| `src/jbot_track/pilot.py`      | `Pilot` (frame pump, the loop, loss detection, undo, snapshots), `Run`, `Step`, `Summary`, `PilotError`, the `Racer` protocol |
| `src/jbot_track/course.py`     | The learned course: `Course`, `Segment`, `SegmentSplitter`, `CourseLearner`, `CourseTracker`, the `CoursePosition` protocol, `UNMAPPED`, `load_course`, `save_course`, `CourseError` |
| `src/jbot_track/tune.py`       | `tune` (coordinate search), `cost`, `neighbours`, `Trial`, `TUNABLE`      |
| `src/jbot_track/trackmap.py`   | The poster as a map (`maps/poster.jpg`, `maps/poster.json`): `load_poster`, `TrackMap` (track pose to map pose, centreline curvature, distance-to-colour fields), `PIXELS_PER_SIDE` |
| `src/jbot_track/localize.py`   | `Localizer` (particle filter: where on the poster, as s along the track, offset, heading), `Estimate`, `wheel_motion(drives, start, end, wheels)` |
| `src/jbot_track/odometry.py`   | `PictureOdometry`: forward travel and turn between two pictures, from the printed ground (needs print in view) |
| `src/jbot_track/wheels.py`     | `WheelModel` (deadbands, forward and turn per duty; `H13` is the old tyres), `calibrate` (test moves on the spot), `load_wheels`/`save_wheels` |
| `src/jbot_track/adaptive.py`   | `AdaptiveSpeed`: a `CoursePosition` that slows the base at each loss and speeds it up while none comes |
| `src/jbot_track/replay.py`     | `replay` (localize a recorded run), `write_video` (camera, vote, map and curvature strip as an mp4) |
| `src/jbot_track/race.py`       | `race` (a run for the phone, by preset mode: `follow`/`course`/`adaptive` wait for the start line, count down, drive and report `RunStatus`; `watch` only looks; `calibrate` measures the wheels into `runs/wheels.json`, which every later run takes each wheel's deadband from. While it waits or watches, at most every 0.15 s on a worker thread, `MapPose` and `PilotView`; never while it drives the laps, where they slowed the pilot), `Preset`, `load_preset`, `PRESETS_SHIPPED`, `WHEELS_SAVED` |
| `presets.json`                 | The presets the phone can start: name, mode, description, gains (the rest default), optional `course` (relative to this file) |
| `src/jbot_track/cli.py`        | `jbot-track` CLI (`main(argv)`): `follow`, `tune`, `replay`, `race`      |
| `tests/frames/`                | Corrected camera frames from lab runs: `on_road`, `start_line`, `hairpin`, `island_near`, `island_deep` |

Units everywhere: ground in marker sides (the side of the poster's ArUco
markers), x right and z forward from the point on the ground below the camera;
curvature in 1 / marker side, positive turns right; wheel commands in the
racer's duty, [-1, 1].

## Use what exists

| Need                                           | Use                                                              |
| ---------------------------------------------- | ---------------------------------------------------------------- |
| Talk to the racer                              | `jbot_station.client.RacerClient` (see `../station/AGENTS.md`); never a socket here |
| Messages and frames                            | `jbot_racing_wire`                                               |
| A `--racer` value to a URL                     | `jbot_station.cli.racer_url`                                     |
| Where a ground point appears, or the reverse   | `ground_to_image(x, z)`, `image_to_ground(u, v)`                 |
| A top-down view of the ground                  | `VIEW.warp(image)` (or your own `BirdsEye`); `nearest=True` for masks |
| Green edge bands, centre-line dashes           | `view = ground_view(bgr)`, then `green_mask(view)`, `dash_mask(view)`; both are computed on the 240x180 ground view, about 4x cheaper than on the picture |
| The road's direction in one frame              | `ArcVoter(length, unknown).vote(bgr, previous, smooth)` gives a `Vote` |
| See what the voter saw                         | `draw_vote(bgr, voter, vote)`, or `jbot-track follow --snaps DIR` |
| Wheel duty from a curvature                    | `command_for(gains, curvature, previous, elapsed)`; `compensate(c)` for the deadband |
| Drive the loop for a while                     | `async with Pilot(racer, snaps) as pilot: run = await pilot.run(gains, seconds)` |
| Gains that depend on where the robot is on the lap | `pilot.run(..., course=CourseTracker(load_course(path)))`; learn one with `course=CourseLearner()`, then `learner.course()` |
| Where the robot is on the poster               | `Localizer(load_poster()).step(bgr, *wheel_motion(drives, last_t, t), start_line)` |
| Look at a recorded run                         | `jbot-track replay RUN_DIR` writes `RUN_DIR.mp4`                 |
| A run the phone starts                         | add a preset to `presets.json`; the racer offers it after `Hello` and runs `jbot-track race --preset NAME` on the robot. `Pilot.run(..., progress=...)` hears every frame, `Pilot.look(gains)` votes without driving |
| Measure this robot's wheels (new tyres, low battery) | the `calibrate-wheels` preset, or `wheels.calibrate(racer, progress)`; `Gains.left_deadband` and `right_deadband` carry the result into control |
| Show the ground the pilot sees, compactly       | `perception.ground_cells(bgr)`: one character per tenth of a marker side |
| Score a run                                    | `run.summary()`, `tune.cost(summary)`                            |
| A racer in tests                               | `ScriptedRacer` in `tests/test_pilot.py`: serves given JPEGs as frames, keeps what was sent |
| A real frame in tests                          | the `frame` fixture in `tests/conftest.py`: `frame("hairpin")`   |

The camera picture is the racer's corrected one (undistorted, 640x480,
`racer/src/jbot_racer/correction.py`); everything here assumes it.

## Two race modes

Both live on `main` and are chosen per run; neither needs a branch.

| Mode | How to run | What changes it |
| --- | --- | --- |
| Follow: the dashes, zero losses first | `follow --laps 3` with gains only | `Gains` in `control.py`, `perception.py` |
| Course map: learned segments, faster on straights | `follow --laps 3 --course course.json` after one `--learn` run | `course.py` and the edited `course.json` |

Without `--course` or `--learn` the course map is `UNMAPPED`, which hands the run's
gains back unchanged, so work on the map cannot move the follow mode's times. A change
to perception or `Gains` moves both; check it on the follow mode first. Record each
measured run in `docs/race-handoff.md` with its mode.

## Run

`--racer` works as in the station: a URL, `HOST` or `HOST:PORT`, defaulting to
`$JBOT_RACER`, then `ws://localhost:8770/ws`.

1. `just station --racer ROBOT max-duty 0.5`: base 0.18 plus steering needs
   more than the racer's default limit.
2. `just track --racer ROBOT follow --seconds 30`: prints one JSON line with
   the gains and the summary (losses, rms_lateral, jitter, mean_drive).
   `--record LABEL` records the run on the robot, `--snaps DIR` saves every
   15th frame beside its vote, `--log FILE` writes every step, `--no-undo`
   ends at the first loss. Any gain can be set: `--base 0.14 --slow 0.05`.
3. `just track --racer ROBOT tune --seconds 8 --rounds 2 --params steer slow smooth --out tune.json`:
   coordinate search from the given gains (or the defaults). Each trial
   prints a JSON line; `--out` is rewritten after every trial with the best
   so far. Cost: `rms_lateral + 0.4 * losses + 0.3 * jitter`.
4. `just track --racer ROBOT follow --laps 3 --seconds 120 --learn course.json`
   from a standing start just behind the line: learns the course from laps 2
   and 3 (between counted crossings), refuses laps that disagree, writes the
   segments with their lengths in command-seconds and prints them. Edit the
   file: `boost` on a straight (cut for its last `brake` fraction), `base` on
   a turn (also used in the brake zone before it). Then `follow --laps 3
   --course course.json`; the step log's `segment` shows where the tracker
   placed the robot (null when lost: the run's gains until the next crossing).

5. `just track replay /abs/path/RUN_DIR` (no robot needed; `just` runs in `track/`): a run recorded with
   `--record` (copy `racer/var/runs/NAME` off the robot) becomes
   `RUN_DIR.mp4`: camera, the voted arcs, where the localizer put the robot on
   the poster (red: good match, orange: fair, purple: poor), and a strip of
   the map's curvature along the track (grey) against the voted curvature at
   each place (red). Three laps take about 20 s on a laptop.

`just racer-dev` gives a simulated racer whose picture is not the poster: the
CLI runs end to end against it, every frame is a loss.

`just track-check` runs ruff format, ruff check, pyright (strict on `src`) and
pytest.

## What was measured

On the course JetBot and poster:

- Wheel deadband about 0.07 duty: below that a wheel does not turn on the
  poster. Hence `compensate`, which starts every non-zero command there.
- 0.1 duty on one wheel turns the robot at about 40 deg/s; spinning on the spot
  at the same duty, about 85 deg/s.
- Camera pitch 34.3-35.6 deg below horizontal and height 0.86-0.94 marker
  sides (solvePnP IPPE_SQUARE on DICT_4X4_50 markers at four distances); the
  code uses 35.0 and 0.90, roll 0.
- Road half-width about 0.45 marker sides from the centre line to the green.
- The island pitfall: inside a U-turn the white island between the two green
  bands looks like road to the clearance score, and the robot drove into it.
  The island has no dashes, so the vote's `best_dash` is about 0 there; ten
  frames in a row without dashes count as off the road.
- Corner losses at speed were fixed by slowing in corners (`slow`), not by
  steering harder.
- Speed, law 0, 30 s each: base 0.05 up to 0.18, with `slow` scaled from 0 to
  0.07, had 0 losses (rms_lateral 0.43-0.46 at 0.11-0.18); base 0.22 had 4
  losses.
- Law 1 (kinematic, speed divided by 1 + slow|k|) was worse: 19 losses in
  30 s at base 0.18 and 9 at 0.12.

## Known limits

- The loop runs on the laptop: a frame travels over Wi-Fi to it and the
  command back, about 0.1 s of latency. Moving perception and control into the
  racer is the next step; this package is where they are proven first.
- `max_duty` must be raised to 0.5 (`just station max-duty 0.5`) for base
  0.18 and above, or the racer clamps the outer wheel in corners
  (0.18 + deadband + steering reaches about 0.4).
- `dash_mask` keeps checker squares of the start line when perspective
  flattens them into elongated blobs, and loses far dashes that perspective
  shortens; the voter copes on the recorded frames, nothing more is known.
- Pitch and height are fixed constants; a robot that tilts (braking,
  bumps) moves the bird's-eye view.
