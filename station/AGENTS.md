# station

`jbot-station`: the laptop side of the racer. An async client for the racer's
one WebSocket and the `jbot-station` CLI on top of it: camera snapshots,
driving, the e-stop, recording runs and pulling them to the laptop. Its users
are an engineer at a terminal and coding agents during a lab session, so every
command prints short, plain lines and exits non-zero with one line on stderr
(`jbot-station: reason`) when it fails. Python 3.12, uv. Read the root
`AGENTS.md` first.

The station is a development tool (root rule 6): nothing the robot needs to
drive a lap may live here.

## Modules

| Module                     | What                                                                 |
| -------------------------- | -------------------------------------------------------------------- |
| `src/jbot_station/client.py` | `RacerClient`: one connection, Hello, latest and next `State`, `send`, frames; `RacerConnectionError`, `RacerError` |
| `src/jbot_station/cli.py`  | `jbot-station` CLI (`main(argv)`), `racer_url`, `describe_runs`      |
| `tests/fake_racer.py`      | `FakeRacer`: the racer's specified behaviour on a loopback port, in its own thread |

## Use what exists

| Need                                        | Use                                                                 |
| ------------------------------------------- | ------------------------------------------------------------------- |
| Talk to the racer                           | `async with RacerClient(url) as racer:`; it has said hello when the block starts |
| Racer name, camera format, command timeout  | `racer.hello`                                                       |
| The robot's state                           | `await racer.next_state()` (fresh); `racer.state` (latest, may be None) |
| Send a command                              | `await racer.send(Drive(...))`, any `jbot_racing_wire` client message |
| Know whether the racer refused it           | send, then wait for a State that shows its effect: an `Error` is raised as `RacerError` from that wait (see the `RacerClient` doc comment) |
| Camera frames                               | `async with aclosing(racer.frames()) as frames:`; video is on only while it runs |
| Overhead pictures (a phone above the track) | `racer.overhead()`, used like `frames()`; `jbot-station snap --overhead` |
| The racer is unreachable or went away       | `RacerConnectionError`, message names the URL                       |
| A `--racer` value to a URL                  | `racer_url("HOST[:PORT]")`                                          |
| Frame counts of runs on disk                | `describe_runs(dir)`; reading a run is `jbot_racing_wire.read_run`  |
| A racer in tests                            | the `racer` fixture (`FakeRacer`): `url`, and what it `received`, `drives`, `sent_frames` |

Message types, the frame and the run log come from `jbot_racing_wire`; never
copy them here.

## Driving a lab session

`--racer` takes a URL, `HOST` or `HOST:PORT`, defaulting to `$JBOT_RACER`,
then `ws://localhost:8770/ws`. Set `JBOT_RACER=ROBOT` once and leave it off.

1. `jbot-station status`: the racer answers; check `state.estopped`,
   `state.max_duty`, `state.camera_fps` (0 means no camera).
2. `jbot-station snap`: save a current frame, prints its path
   (`snaps/YYYYMMDD-HHMMSS.jpg`, or `--out PATH`). Look at it before driving.
3. `jbot-station max-duty 0.3`: a low limit while trying things.
4. `jbot-station drive 0.2 0.2 --seconds 1`: both wheels at that duty, then
   stop. Prints the applied duty once, so clamping shows. At most 10 s.
5. `jbot-station stop`, `jbot-station estop`, `jbot-station estop --release`.
   The e-stop latches: `drive` fails until it is released.
6. `jbot-station record start LABEL` prints the run name; drive; then
   `jbot-station record stop` prints the recorded frame count.
7. `jbot-station pull USER@HOST` rsyncs the robot's
   `~/jbot-racing/racer/var/runs/` into the repository's `data/runs`
   (`--dest DIR`) and lists every run there with its frame count.

The racer stops the motors when commands stop arriving and when the driving
connection closes, so an interrupted `drive` stops the robot even if its final
stop is lost; Ctrl+C also sends one.

## Run and test

- `just station ARGS` from the repository root, or `uv run jbot-station ARGS`
  here. `just racer-dev` gives a simulated racer on `localhost`.
- `just station-check` runs ruff format, ruff check, pyright (strict on
  `src`) and pytest. The tests run the client and the CLI (through
  `main(argv)`) against `FakeRacer` on the real `websockets` server.
