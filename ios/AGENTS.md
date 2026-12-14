# iOS app

JBot Racing: a SwiftUI remote for the racer. It shows the robot camera full
screen, drives with a stick, latches the e-stop, starts and stops recording,
and streams the phone's own sensors (IMU, ARKit pose, printed codes) to the
racer when the phone rides on the robot. A second phone on a stand above the
track can send its ultra-wide camera to the racer as the overhead camera. iOS 26+, Swift 6 language mode,
Liquid Glass. The app target in `App/` is only the composition root;
everything else is a module in the local package `Packages/RacingKit`.

The app talks to one racer over `ws://HOST:8770/ws` (`wire/AGENTS.md`). There
is no hub, no discovery and no token: the address is typed once and saved.

## Modules

| Module                | What                                                                 |
| --------------------- | -------------------------------------------------------------------- |
| `RacingWire`          | The app's mirror of the wire: message structs, strict JSON encode/decode, binary camera frames and overhead pictures, run label rule. No dependencies. |
| `RacingLink`          | `RacerLink`: connect, reconnect with backoff, silence watchdog, newest state, notices from racer errors (coalesced), e-stop latch, camera frames with video on/off by consumer count, overhead pictures both ways (sent newest only; received like camera frames). `RacerAddress` (typed address, saved in `UserDefaults`). `DriveSender` and stick mixing. Transport behind `RacerTransport`. |
| `RacingMotion`        | CoreMotion device motion as `imu` samples behind `MotionSource`, with `SimulatedMotionSource`; `MotionStream` streams and shows the yaw rate. |
| `RacingTracking`      | ARKit world tracking (gravity, horizontal planes) and DataMatrix/QR/Aztec codes placed on the floor, behind `TrackingSession`, with `SimulatedTrackingSession`; pure raycast geometry in `TrackingGeometry.swift`. |
| `RacingDesign`        | Tokens and Liquid Glass primitives, the stick and the e-stop button. The only place glass APIs appear. |
| `RacingPilotView`     | `PilotViewPanel`: what the onboard pilot sees (`pilot_view`): the ground ahead from above, the candidate arcs by score, the chosen arc, and steering, match, dash and wheel readouts. `MatchGrade` colours and titles. |
| `FeatureDrive`        | Main screen: robot camera, status chips, duty readout (opens drive tuning with a zoom), notices, stick, e-stop, Race button, and the pilot view over the camera (runs the racer's "watch" preset while open, if no other run is going). |
| `FeatureControlPanel` | Controls sheet: racer address and connection, recording, phone sensors. Drive tuning (`DriveTuningPanel`, also pushed from Controls): live wheel duty, stick layout, throttle curve, steering, stick scale, max duty, wheel ramp, wheel calibration (the "calibrate" preset and its result), onboard pilot presets. |
| `FeatureRace`         | Race sheet: start autonomous laps (presets that drive laps), follow the run live on the poster map, in the pilot view or from the overhead camera (a view the app passes in), stop it, read the result and lap times. Bundles the poster map (`Resources/poster.jpg`, `poster.json`). |
| `FeatureOverhead`     | Overhead camera: `OverheadCameraView`, the full-screen screen that sends this phone's ultra-wide camera to the racer (opened from Controls), with the camera behind `OverheadCamera` (`DeviceOverheadCamera`, `SimulatedOverheadCamera`); `OverheadFeed`, the racer's overhead pictures for the Race sheet. |

Dependency rule, enforced by `Package.swift`: features depend on
`RacingDesign`, `RacingPilotView`, `RacingLink`, `RacingMotion`,
`RacingTracking` and `RacingWire`, never on each other (`FeatureOverhead` uses only
`RacingDesign`, `RacingLink` and `RacingWire`). `RacingLink`,
`RacingMotion` and `RacingTracking` depend only on `RacingWire`;
`RacingPilotView` only on `RacingDesign` and `RacingWire`; `RacingWire` and
`RacingDesign` depend on nothing. The app target wires features together through bindings
(see `App/JBotRacingApp.swift`).

`RacingWire` is the one hand-written copy of the wire in Swift. When a message
in `wire/src/jbot_racing_wire/messages.py` changes, change `Messages.swift`
and `Codec.swift` in the same PR, with a test in `RacingWireTests`. The racer
refuses missing or extra fields and non-finite numbers, so the encoder never
sends them.

## Use what exists

| Need                                   | Use                                                        |
| -------------------------------------- | ---------------------------------------------------------- |
| Spacing, corner radius, animation      | `Spacing`, `Radius`, `Motion` in `RacingDesign/Tokens.swift` |
| Round icon button over the camera      | `GlassIconButton` in `RacingDesign/GlassIconButton.swift`  |
| Floating card over the camera          | `HUDPanel` in `RacingDesign/HUDPanel.swift`                |
| Status pill with a dot                 | `StatusChip` in `RacingDesign/StatusChip.swift`            |
| Status dot with a label in a `Form`    | `StatusLabel` in `RacingDesign/StatusLabel.swift`          |
| Analogue stick                         | `GlassJoystick` in `RacingDesign/GlassJoystick.swift`      |
| E-stop with latched state and release confirmation | `EstopButton` in `RacingDesign/EstopButton.swift` |
| Send a message to the racer            | `RacerLink.send(_:)`; `engageEstop()` / `releaseEstop()` for the e-stop |
| Racer state, hello, connection, notices | `RacerLink.latest`, `.hello`, `.state`, `.notice`         |
| Camera frames                          | `RacerLink.frames()`, newest only; video is on while any consumer iterates |
| Overhead pictures from the racer       | `RacerLink.overheadFrames()`, like `frames()`; `OverheadFeed` in `FeatureOverhead` shows them |
| Send this phone's overhead picture     | `RacerLink.sendOverhead(_:)`, newest only; `OverheadCamera` takes the pictures |
| Binary frame / overhead picture bytes  | `Frame(decoding:)`, `Frame(decodingOverhead:)`, `Frame.isOverhead(_:)`, `.encoded()`, `.encodedOverhead()` in `RacingWire/Frame.swift` |
| Stick to wheel duty, throttle curve    | `Drive(throttle:turn:scale:turnWeight:throttleExpo:)`, `Drive.throttleCurve` in `RacingLink/DriveControl.swift` |
| Wheel duty bars                        | `WheelDutyRows` in `RacingDesign/WheelDutyRows.swift`      |
| Run presets, run status, lap times     | `RacerLink.presets`, `.run`, `.lapTimes`; `RunPhase.isFinal`; `RunPreset.Mode`, `.drivesLaps` (find presets by mode, not name) |
| Run status message for people          | `RunStatus.displayMessage` in `RacingLink/RunMessage.swift` (the app's text for the pilot's English messages it recognises) |
| What the pilot sees                    | `RacerLink.pilotView`; `PilotViewPanel` in `RacingPilotView` |
| Wheel calibration result               | `RacerLink.wheelCalibration` |
| Good / fair / poor from fit or quality | `MatchGrade(score:)` in `RacingWire`; `.color`, `.title` in `RacingPilotView` |
| Robot on the poster map, recent trail  | `RacerLink.mapPose`, `.mapTrail`; `PosterMap.poster` and `RaceMapSection` in `FeatureRace/RaceMap.swift` |
| Repeat a drive while held, stop once   | `DriveSender` in `RacingLink/DriveControl.swift`           |
| Typed and saved racer address          | `RacerAddress` in `RacingLink/RacerAddress.swift`          |
| Reconnect backoff                      | `ReconnectPolicy` in `RacingLink/ReconnectPolicy.swift`    |
| Phone IMU samples, yaw rate            | `MotionStream`, `Imu.yawRate` in `RacingMotion`            |
| Phone pose and printed codes           | `TrackingSession` (`ARKitTrackingSession`, `SimulatedTrackingSession`) |
| Pixel to floor, code corners, device orientation | `PinholeCamera`, `HorizontalPlane`, `MarkerCorners`, `DeviceFrame` in `RacingTracking/TrackingGeometry.swift` |
| Run label rule                         | `RunLabel.isValid` in `RacingWire/Messages.swift`          |

## Localization

The app is in Traditional Chinese (`zh-Hant`, the development language) and
English. Every user-facing string is a `LocalizedStringKey` literal or
`String(localized:)` with the English text as its key; package code uses the
main bundle, so the one catalog `App/Localizable.xcstrings` (and
`App/InfoPlist.xcstrings` for the permission prompts) holds every translation.
A new or changed string needs its `zh-Hant` entry there: build with
`SWIFT_EMIT_LOC_STRINGS=YES`, then
`xcrun xcstringstool sync App/Localizable.xcstrings --stringsdata …` with the
`.stringsdata` files from DerivedData, and fill in the new entries. Text from
the racer (preset names, notices, `run_status.message` it does not recognise)
is shown as sent.

## UI rules

- Liquid Glass only through `RacingDesign`. Features never call
  `glassEffect`, `GlassEffectContainer` or glass button styles, and never
  hard-code spacing.
- Native presentations first: `.sheet`, `NavigationStack`, `Form`,
  `confirmationDialog`, system button roles. Build custom chrome only when no
  system presentation fits (the stick and the HUD).
- Support Dynamic Type (the HUD caps at `.xxLarge`), VoiceOver labels on every
  icon-only control, named nudge actions on the stick, Reduce Motion
  (`Motion.*(reduceMotion:)`) and Reduce Transparency.
- Every screen works in all four orientations. Lay out from the safe area,
  never from the device orientation.
- The status bar stays visible. The camera is full-bleed under it; corner
  controls sit inside the safe area.
- The e-stop is always one tap away on the main (drive) screen; sheets and
  inner menus have none. Releasing it always asks first. The Race sheet has
  its own Stop Run.
- Restraint: system materials, system typography, one accent used sparingly.
  The e-stop is the only red fill. Foregrounds use `.primary`/`.secondary`.
- The phone's own camera is never shown, except on the overhead camera
  screen, which shows what it sends; tracking runs headless.

## UI performance

- Camera JPEGs decode off the main actor (`RacerCameraView.decode`), and only
  the newest frame is kept; a slow decoder drops frames, it never queues them.
- `RacerLink.latest` changes at the racer's state rate; read it only in small
  leaf views (chips, duty readout).
- Sensor messages go through their own outbox, bounded to the newest 64, so a
  slow socket never delays a drive or an e-stop.
- `MotionStream.yawRate` and the tracking readout update at most about 10 Hz
  and 1 Hz; samples are sent at full rate without touching the UI.
- Group neighbouring glass in `GlassEffectContainer`; never glass over glass.

## Poster map

`Packages/RacingKit/Sources/FeatureRace/Resources/poster.jpg` and `poster.json`
are copies of `track/src/jbot_track/maps/poster.jpg` and `poster.json`, the
map `map_pose` coordinates refer to. When the poster map changes in `track/`,
copy both again:

```sh
cp track/src/jbot_track/maps/poster.{jpg,json} ios/Packages/RacingKit/Sources/FeatureRace/Resources/
```

## Add a feature module

1. Add `Sources/Feature<Name>/` and a `.target` in `Package.swift` depending
   only on shared modules; add the product to `project.yml`.
2. Expose one public view taking its dependencies and bindings.
3. Compose it in `App/JBotRacingApp.swift` and regenerate the project.

## Run

The repository has no `just` recipes for the app yet; run the tools from
`ios/`. XcodeGen and SwiftFormat come from mise; without a pinned version in
this repository, set them in the environment:

```sh
export MISE_XCODEGEN_VERSION=2.49.1 MISE_SWIFTFORMAT_VERSION=0.64.8
xcodegen generate                 # JBotRacing.xcodeproj, gitignored
swiftformat --lint .              # swiftformat . to fix
xcodebuild test -project JBotRacing.xcodeproj -scheme JBotRacing \
  -destination "platform=iOS Simulator,name=iPhone 17 Pro" -quiet
```

- Tests: `RacingWireTests`, `RacingLinkTests` (in-memory transport and a
  manual clock), `RacingMotionTests`, `RacingTrackingTests`.
- Overhead camera: Controls > Overhead Camera turns the phone's sensors off
  (ARKit and `AVCaptureSession` compete for the camera) and sends about 10
  pictures a second, the long side 960 px, JPEG quality 0.6, `t` the phone's
  Unix time at capture, in the sensor's landscape orientation. The simulator
  sends `SimulatedOverheadCamera`'s drawn poster with a dot going round.
- Against a simulated racer: `cd racer && uv run jbot-racer --sim`, then in
  the app Controls > Racer, enter `localhost` (or `localhost:PORT`). The app
  reconnects to the saved address on launch.
- The simulator uses `SimulatedMotionSource` and `SimulatedTrackingSession`:
  a slow yaw, and a pose circling four simulated codes (`sim-1`…`sim-4`), so
  the sensor flow and the racer's handling of `imu`, `pose` and `marker` run
  end to end without a phone.
- Running on a device: copy `Local.xcconfig.example` to `Local.xcconfig` and
  set your team (bundle ID comes from `Config/Signing.xcconfig`).
- Local Network access is needed to reach the racer; tracking asks for the
  camera the first time it is switched on. The screen stays awake while a
  phone sensor streams or the overhead camera is open.

## Unverified hardware behaviour

None of this has run on a real phone or a real JetBot yet:

- ARKit tracking, plane detection and the pose rate on a device.
- Vision code detection at 5 Hz, and the corner order it reports: the code
  assumes Vision names corners after the code as printed, which the geometry
  tests take as given.
- The device-frame orientation sent in `pose` (camera frame turned by a
  quarter turn about z), checked only against the unit test.
- CoreMotion samples, units and timestamps on a device.
- A WebSocket to a racer over Wi-Fi, frame rates and latency, Local Network
  permission prompts.
- The overhead camera on a device: the ultra-wide format chosen, the picture
  rate and size per picture, the capture timestamp against the phone's clock,
  and switching between ARKit and the overhead camera.
