# JBot Racing

A JetBot that follows the road printed on a poster, for the course race. The
robot runs one server (`racer`) that owns the camera, the motors and every
safety rule. During development a web dashboard, an iPhone app and a laptop
CLI (`station`) connect to it to watch the camera, drive, record runs and
tune; the phone, strapped to the robot, also reports its IMU, its ARKit pose
and the printed markers it sees, for calibration; in the race the driving loop runs on
the robot with nothing connected.

```
track (laptop pilot) ──┐
station (laptop CLI) ──┤
iPhone app           ──┤
dashboard (browser)  ──┼── WebSocket ── racer (JetBot) ── camera (CSI), motors (I2C)
                       │                    └── runs on disk ── rsync ──> data/runs/
```

| Path       | What                                                                  | Stack                         |
| ---------- | --------------------------------------------------------------------- | ----------------------------- |
| `wire/`    | `jbot-racing-wire`: every message, the camera frame and the run log   | Python 3.12, uv, no deps      |
| `racer/`   | On-robot server: camera, motors, drive safety, recorder; serves the dashboard | Python 3.12, uv, websockets |
| `station/` | Laptop client and CLI: snapshot, drive, record, pull runs             | Python 3.12, uv, websockets   |
| `track/`   | Road following: bird's-eye view, arc voting, controller, auto-tuning; drives the racer from the laptop | Python 3.12, uv, OpenCV |
| `dashboard/` | Web dashboard, served by the racer: camera view, drive, record      | React 19, Vite, Astryx        |
| `ios/`     | iPhone app: remote control, status, phone sensors (IMU, ARKit pose, markers) | Swift 6, SwiftUI, ARKit, CoreMotion |
| `calibration/` | This robot's camera intrinsics and tint profile, applied by the racer |                           |
| `docs/`    | Architecture, the handoff notes, decision records                     |                               |
| `data/`    | Runs and calibration pulled from the robot; not in git                |                               |

Where things stand, what was measured on the real robot and what comes next:
`docs/handoff.md`. Planned, not built yet: moving the `track` pilot onto the
robot (rule 6), `sim/` (planar renderer of the poster and a differential-drive
model behind the racer's hardware interfaces), `train/` (datasets from
recorded runs, a perception model, export).

Each package has its own `AGENTS.md`. Read the root one and the one for the
package you are changing. `docs/architecture.md` explains the design.

## Commands

`just` lists everything. The ones you need:

- `mise install`, then `just setup`, once after cloning
- `just fmt` to format; `just lint` for the fast checks
- `just check` before every push
- `just racer-dev` runs the racer on a laptop with a simulated camera and
  motors; after `just dashboard-build` the dashboard is at
  `http://localhost:8770/`. `just dashboard-dev` serves it with hot reload
- `just racer-deploy USER@HOST` installs the racer on a JetBot and restarts its
  service on the new code
- `just racer-install USER@HOST --max-duty 0.6` (once per robot) makes the
  racer a systemd user service: it starts on boot and after a crash, with the
  options saved in `~/jbot-racing/racer.env`
- `just racer-start USER@HOST [OPTIONS]` / `just racer-stop USER@HOST` restart
  or stop that service; options given replace the saved ones.
  `just racer-log USER@HOST` follows its log
- `just station ARGS` runs the station CLI, e.g. `just station snap`
- `just track --racer HOST follow` drives the real robot round the track
  from the laptop; `just track --racer HOST tune` searches its gains

## Rules

1. **Data that crosses a process boundary is defined once, in `wire/`.**
   Messages, the binary camera frame and the run log all live there. Add the
   type to `wire/`, then use it from the racer and the station. No
   hand-written copies in Python, no extra HTTP endpoints, no extra sockets.
   The dashboard and the phone app each mirror it once, by hand, in
   `dashboard/src/wire/` and the `RacingWire` Swift module; a wire change
   updates the mirrors it affects in the same PR.
2. **Look before you build.** Every package `AGENTS.md` has a "Use what exists"
   table. If what you need is there, use it. If it is nearly there, extend it
   in place. Add the new shared piece to the table in the same PR.
3. **Respect module boundaries.** import-linter and ESLint enforce them; a boundary
   error means the design needs a shared home for the code, not a lint
   exception.
4. **One concern per PR, one package per PR** (plus `wire/` when needed).
5. **Hardware stays behind an interface.** The camera and the motors each have
   a simulated implementation so every package runs on a laptop. New hardware
   code ships with its simulated counterpart.
6. **The race does not need the network.** Anything the robot needs to drive a
   lap runs in the racer. The station, the dashboard and the phone app are development
   tools and may disappear at any moment.

## Code style

Write what a careful engineer on the team would write.

- Build what the task needs. No speculative options, config flags, base classes
  or "manager" layers for a single implementation.
- Names carry the meaning. Comments explain why, not what; no comments that
  restate the code, narrate the change, or mark sections. A doc comment on a
  public type or function is worth writing when it states a contract the
  signature cannot: units, coordinate frame, ownership, failure behaviour.
- Handle errors where something useful can be done with them. Do not wrap code
  in catch-all handlers that log and continue.
- Delete code instead of commenting it out. No TODO without an issue link.
- Tests assert behaviour through public interfaces. No tests that restate the
  implementation or only exercise mocks.
- Formatting and lint are whatever the package tooling says; do not argue with
  it in code review.

## Git

- Branch from `main`: `feat/…`, `fix/…`, `chore/…`. Rebase, do not merge `main`
  into your branch.
- Conventional Commits, scoped by package: `feat(racer): record runs`.
- Keep PRs under ~400 changed lines. Split otherwise.
- Say in the PR what you verified and on what (simulated, real robot).
  Unverified hardware behaviour must be stated, not implied.

## Safety

The robot moves. The racer keeps the command timeout (motors stop when
commands stop arriving), and nothing may bypass `max_duty` or the e-stop
latch. These rules live in `racer/src/jbot_racer/drive/`, which never imports
the network, and must hold with every client gone.
