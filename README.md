# JBot Racing

A JetBot (Jetson Nano) that follows the road printed on a floor poster, built
for a course race.

- **racer**: one server on the robot owns the CSI camera, the motors and every
  safety rule; it undistorts and colour-corrects the camera picture and
  records runs.
- **track**: road following from a bird's-eye view: arc voting against the
  green road edges and the dashed centre line, corner slow-down, recovery by
  backing out, and gain auto-tuning on the real track.
- **dashboard** (React), an **iPhone app** (SwiftUI, ARKit) and a laptop CLI
  (**station**) to watch, drive, record and calibrate during development.

Start with [`AGENTS.md`](AGENTS.md) for the layout and the rules,
[`docs/architecture.md`](docs/architecture.md) for the design, and
[`docs/handoff.md`](docs/handoff.md) (Traditional Chinese) for where things
stand and what was measured on the real robot.

```bash
mise install && just setup
just racer-dev            # simulated robot at http://localhost:8770/
just check                # every package's checks
```
