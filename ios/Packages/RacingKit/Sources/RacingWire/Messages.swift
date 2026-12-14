import Foundation

/// The racer's JSON messages, mirrored by hand from `wire/src/jbot_racing_wire/messages.py`
/// and `codec.py`. This module is the one place the app copies `wire/`: a change there
/// updates it and its tests in the same PR. Python's `State`, `Error` and `Record` are
/// `StateMessage`, `ErrorMessage` and `RecordMessage` here, so they do not shadow SwiftUI's
/// `State` and Swift's `Error`, as the dashboard's mirror names them.
public enum Wire {
    public static let defaultPort = 8770
    public static let webSocketPath = "/ws"
}

/// Wheel duty in [-1, 1]; positive drives the robot forward. The racer clamps it to
/// `max_duty` and stops the motors unless another `Drive` arrives within the command timeout.
public struct Drive: Equatable, Sendable {
    public var left: Double
    public var right: Double

    public static let stop = Drive(left: 0, right: 0)

    public init(left: Double, right: Double) {
        self.left = left
        self.right = right
    }
}

/// Engage or release the e-stop latch. While engaged nothing moves the motors.
public struct Estop: Equatable, Sendable {
    public var engaged: Bool

    public init(engaged: Bool) {
        self.engaged = engaged
    }
}

/// New duty limit in (0, 1].
public struct SetMaxDuty: Equatable, Sendable {
    public var maxDuty: Double

    public init(maxDuty: Double) {
        self.maxDuty = maxDuty
    }
}

/// How fast either wheel may speed up under `manualDrive`, duty per second, in
/// `SetManualRise.range`; lower keeps a wheel from spinning on the poster. The racer starts
/// at `SetManualRise.racerDefault` and does not report it, so a client that changes it keeps
/// its own value and sends it again on every connection.
public struct SetManualRise: Equatable, Sendable {
    public var perS: Double

    public static let range: ClosedRange<Double> = 0.2 ... 20
    public static let racerDefault = 1.5

    public init(perS: Double) {
        self.perS = perS
    }
}

/// Start (`on`) or stop a run. `label` becomes part of the run's name and must pass
/// `RunLabel.isValid` to start one; stopping ignores it.
public struct RecordMessage: Equatable, Sendable {
    public var on: Bool
    public var label: String

    public init(on: Bool, label: String) {
        self.on = on
        self.label = label
    }
}

/// Start or stop camera frames on this connection. Off until asked for.
public struct Video: Equatable, Sendable {
    public var on: Bool

    public init(on: Bool) {
        self.on = on
    }
}

/// Start or stop overhead pictures (`Frame.encodedOverhead()`) on this connection: what a
/// phone above the track sends the racer. Off until asked for; a phone that sends them needs
/// no message first.
public struct Overhead: Equatable, Sendable {
    public var on: Bool

    public init(on: Bool) {
        self.on = on
    }
}

/// Start the racer's onboard pilot with one of its `RunPreset`s (by `name`) for `laps` laps,
/// from just behind the start line; `record` records the run. The racer refuses it while a
/// run is going. `stop_run`, which stops that run, has no fields.
public struct StartRun: Equatable, Sendable {
    public var preset: String
    public var laps: Int
    public var record: Bool

    public init(preset: String, laps: Int, record: Bool) {
        self.preset = preset
        self.laps = laps
        self.record = record
    }
}

/// One CoreMotion device-motion sample, all in the CoreMotion device frame. `t` is the
/// phone's Unix time in seconds at the sample; `gyro*` is rotation rate in rad/s,
/// `accel*` user acceleration (gravity removed) in m/s², `gravity*` the gravity vector
/// in m/s².
public struct Imu: Equatable, Sendable {
    public var t: Double
    public var gyroX, gyroY, gyroZ: Double
    public var accelX, accelY, accelZ: Double
    public var gravityX, gravityY, gravityZ: Double

    public init(
        t: Double,
        gyro: SIMD3<Double>,
        accel: SIMD3<Double>,
        gravity: SIMD3<Double>,
    ) {
        self.t = t
        (gyroX, gyroY, gyroZ) = (gyro.x, gyro.y, gyro.z)
        (accelX, accelY, accelZ) = (accel.x, accel.y, accel.z)
        (gravityX, gravityY, gravityZ) = (gravity.x, gravity.y, gravity.z)
    }

    public var gyro: SIMD3<Double> {
        SIMD3(gyroX, gyroY, gyroZ)
    }

    public var gravity: SIMD3<Double> {
        SIMD3(gravityX, gravityY, gravityZ)
    }
}

/// How far ARKit trusts a pose, as `ARCamera.TrackingState` reports it.
public enum PoseTracking: String, Equatable, Sendable {
    case normal
    case limited
    case notAvailable = "not_available"
}

/// The device pose in ARKit's world frame: metres, +y up against gravity, origin where
/// the tracking session started. `t` is the phone's Unix time in seconds at the camera
/// frame; `q*` is the device orientation as a unit quaternion.
public struct Pose: Equatable, Sendable {
    public var t: Double
    public var x, y, z: Double
    public var qx, qy, qz, qw: Double
    public var tracking: PoseTracking

    public init(t: Double, position: SIMD3<Double>, orientation: SIMD4<Double>, tracking: PoseTracking) {
        self.t = t
        (x, y, z) = (position.x, position.y, position.z)
        (qx, qy, qz, qw) = (orientation.x, orientation.y, orientation.z, orientation.w)
        self.tracking = tracking
    }
}

public enum MarkerSymbology: String, Equatable, Sendable, CaseIterable {
    case dataMatrix = "datamatrix"
    case qr
    case aztec
}

/// One printed code seen in one detection pass, in the same frame as `Pose`. `t` is the
/// phone's Unix time in seconds at the camera frame; `corners` are top-left, top-right,
/// bottom-right and bottom-left of the code as printed, in metres.
public struct Marker: Equatable, Sendable {
    public var t: Double
    public var payload: String
    public var symbology: MarkerSymbology
    public var corners: [SIMD3<Double>]

    public init(t: Double, payload: String, symbology: MarkerSymbology, corners: [SIMD3<Double>]) {
        precondition(corners.count == 4, "A marker has four corners")
        self.t = t
        self.payload = payload
        self.symbology = symbology
        self.corners = corners
    }
}

/// Once per connection. `cameraFps` is the configured rate.
public struct Hello: Equatable, Sendable {
    public var name: String
    public var cameraWidth: Int
    public var cameraHeight: Int
    public var cameraFps: Int
    public var commandTimeoutS: Double

    public init(name: String, cameraWidth: Int, cameraHeight: Int, cameraFps: Int, commandTimeoutS: Double) {
        self.name = name
        self.cameraWidth = cameraWidth
        self.cameraHeight = cameraHeight
        self.cameraFps = cameraFps
        self.commandTimeoutS = commandTimeoutS
    }
}

/// At 10 Hz. `t` is the robot's Unix time in seconds; `left`/`right` are the duty the
/// motors have now, after the safety rules; `recording` is the current run's name;
/// `cameraFps` is measured, 0 while the camera delivers nothing.
public struct StateMessage: Equatable, Sendable {
    public var t: Double
    public var left: Double
    public var right: Double
    public var estopped: Bool
    public var maxDuty: Double
    public var recording: String?
    public var recordedFrames: Int
    public var cameraFps: Double

    public init(
        t: Double,
        left: Double,
        right: Double,
        estopped: Bool,
        maxDuty: Double,
        recording: String?,
        recordedFrames: Int,
        cameraFps: Double,
    ) {
        self.t = t
        self.left = left
        self.right = right
        self.estopped = estopped
        self.maxDuty = maxDuty
        self.recording = recording
        self.recordedFrames = recordedFrames
        self.cameraFps = cameraFps
    }
}

/// One way the onboard pilot can drive, offered for `StartRun`. The racer sends one per
/// preset right after `hello`. `mode` is one of the `Mode` constants; a mode this app does
/// not know is kept as sent.
public struct RunPreset: Equatable, Sendable, Identifiable {
    public var name: String
    public var mode: String
    public var description: String

    public enum Mode {
        /// Follows the road.
        public static let follow = "follow"
        /// Follows the road with the course map.
        public static let course = "course"
        /// Drives, adjusting its own speed from its losses.
        public static let adaptive = "adaptive"
        /// Measures the wheels with short test moves on the spot.
        public static let calibrate = "calibrate"
        /// Only looks and sends `PilotView`; never drives, and manual driving stays allowed.
        public static let watch = "watch"
    }

    public var id: String {
        name
    }

    /// Whether the preset drives laps, as opposed to calibrating the wheels or only watching.
    public var drivesLaps: Bool {
        mode != Mode.calibrate && mode != Mode.watch
    }

    public init(name: String, mode: String, description: String) {
        self.name = name
        self.mode = mode
        self.description = description
    }
}

/// A run's phases in order. "placing" waits for the robot to be put just behind the start
/// line, facing along the track.
public enum RunPhase: String, Equatable, Sendable, CaseIterable {
    case starting
    case placing
    case countdown
    case running
    case finished
    case failed
    case stopped

    /// The run is over; nothing follows.
    public var isFinal: Bool {
        switch self {
        case .finished, .failed, .stopped: true
        case .starting, .placing, .countdown, .running: false
        }
    }
}

/// How the run started by `StartRun` is going, a few times a second and on every change of
/// phase; the latest also right after connecting. Times are seconds since the robot started
/// driving; `lastLapS` and `bestLapS` are 0 before the first lap. `lap` counts laps done.
/// `curvature` (1 / marker side, positive right) and `quality` are the pilot's latest vote;
/// `startLine` is whether the start line is in view just ahead. `message` is for people.
public struct RunStatus: Equatable, Sendable {
    public var run: String
    public var preset: String
    public var phase: RunPhase
    public var message: String
    public var laps: Int
    public var lap: Int
    public var losses: Int
    public var elapsedS: Double
    public var lastLapS: Double
    public var bestLapS: Double
    public var startLine: Bool
    public var curvature: Double
    public var quality: Double

    public init(
        run: String,
        preset: String,
        phase: RunPhase,
        message: String,
        laps: Int,
        lap: Int,
        losses: Int,
        elapsedS: Double,
        lastLapS: Double,
        bestLapS: Double,
        startLine: Bool,
        curvature: Double,
        quality: Double,
    ) {
        self.run = run
        self.preset = preset
        self.phase = phase
        self.message = message
        self.laps = laps
        self.lap = lap
        self.losses = losses
        self.elapsedS = elapsedS
        self.lastLapS = lastLapS
        self.bestLapS = bestLapS
        self.startLine = startLine
        self.curvature = curvature
        self.quality = quality
    }
}

/// Where the pilot of the run that is going places the robot on the poster map, several
/// times a second, including while placing; passed on by the racer like `RunStatus`.
/// `x`, `y` are pixels of `track`'s poster map picture (x right, y down, 100 to a marker
/// side); `heading` is the forward direction in radians in that frame, 0 along +x and
/// positive turning right (clockwise on screen). `s` is marker sides driven along the
/// centreline since the start line. `fit` is how well the camera matches the map there:
/// above 1.6 good, below 1.2 poor.
public struct MapPose: Equatable, Sendable {
    public var run: String
    public var x: Double
    public var y: Double
    public var heading: Double
    public var s: Double
    public var fit: Double

    public init(run: String, x: Double, y: Double, heading: Double, s: Double, fit: Double) {
        self.run = run
        self.x = x
        self.y = y
        self.heading = heading
        self.s = s
        self.fit = fit
    }
}

/// How well the pilot's camera matches what it expects, by the wire's thresholds for
/// `MapPose.fit`, `PilotView.quality` and `RunStatus.quality`: above 1.6 good, below 1.2 poor.
public enum MatchGrade: Equatable, Sendable {
    case good
    case fair
    case poor

    public init(score: Double) {
        self = score > 1.6 ? .good : score >= 1.2 ? .fair : .poor
    }
}

/// What the pilot of the run that is going sees, about 5 times a second while a run of any
/// mode is going; passed on by the racer like `MapPose`. Lengths are marker sides in the
/// robot frame: origin at the robot, z forward, x right.
///
/// `curvature` is the chosen arc (1 / marker side, positive turns right), `quality` its score
/// (above 1.6 good, below 1.2 poor), `dash` its dash support in [0, 1] (about 0 when it
/// follows no dashes), `startLine` whether the start line's checker is just ahead, `left`
/// and `right` the duty last sent to each wheel. `scores` holds one score per curvature of
/// `candidateCurvatures`, each arc `look` long. `cells` is the ground ahead, `cellsWide` by
/// `cellsDeep`, row by row from the farthest row, each left to right, spanning `xMin` to
/// `xMax` and `zMin` to `zMax`.
public struct PilotView: Equatable, Sendable {
    public var run: String
    public var curvature: Double
    public var quality: Double
    public var dash: Double
    public var startLine: Bool
    public var left: Double
    public var right: Double
    public var look: Double
    public var scores: [Double]
    public var cells: [Cell]
    public var cellsWide: Int
    public var cellsDeep: Int
    public var xMin: Double
    public var xMax: Double
    public var zMin: Double
    public var zMax: Double

    /// What the camera saw in one cell of the ground ahead, by its wire character.
    public enum Cell: Character, Equatable, Sendable {
        /// The white road or poster.
        case road = "."
        /// The green edge.
        case edge = "g"
        /// Dashes, the start line, markers.
        case dark = "d"
        /// Out of the camera's view.
        case unseen = " "
    }

    /// The curvature of each candidate arc, from -3.0 to 3.0 in steps of 0.1, in the order
    /// of `scores`.
    public static let candidateCurvatures: [Double] = (-30 ... 30).map { Double($0) / 10 }

    public init(
        run: String,
        curvature: Double,
        quality: Double,
        dash: Double,
        startLine: Bool,
        left: Double,
        right: Double,
        look: Double,
        scores: [Double],
        cells: [Cell],
        cellsWide: Int,
        cellsDeep: Int,
        xMin: Double,
        xMax: Double,
        zMin: Double,
        zMax: Double,
    ) {
        self.run = run
        self.curvature = curvature
        self.quality = quality
        self.dash = dash
        self.startLine = startLine
        self.left = left
        self.right = right
        self.look = look
        self.scores = scores
        self.cells = cells
        self.cellsWide = cellsWide
        self.cellsDeep = cellsDeep
        self.xMin = xMin
        self.xMax = xMax
        self.zMin = zMin
        self.zMax = zMax
    }
}

/// What a calibration run measured, once when it ends; the racer repeats the latest after
/// `hello`. The deadbands are the duty at which each wheel starts to move the robot;
/// `forward` is marker sides per second per unit of duty above the deadband with both wheels
/// forward; `turn` is radians per second to the right per unit of wheel difference (left minus
/// right, each above its deadband). `t` is the robot's Unix time in seconds of the measurement.
public struct WheelCalibration: Equatable, Sendable {
    public var run: String
    public var leftDeadband: Double
    public var rightDeadband: Double
    public var forward: Double
    public var turn: Double
    public var t: Double

    public init(run: String, leftDeadband: Double, rightDeadband: Double, forward: Double, turn: Double, t: Double) {
        self.run = run
        self.leftDeadband = leftDeadband
        self.rightDeadband = rightDeadband
        self.forward = forward
        self.turn = turn
        self.t = t
    }
}

/// A request the racer refused, and why.
public struct ErrorMessage: Equatable, Sendable {
    public var message: String

    public init(message: String) {
        self.message = message
    }
}

public enum ClientMessage: Equatable, Sendable {
    case drive(Drive)
    /// A person's stick, one command per wheel in [-1, 1]. The racer turns it into duty with
    /// the robot's wheel calibration (deadband, how fast a wheel may speed up), then treats it
    /// as a `drive`.
    case manualDrive(Drive)
    case estop(Estop)
    case setMaxDuty(SetMaxDuty)
    case setManualRise(SetManualRise)
    case record(RecordMessage)
    case video(Video)
    case overhead(Overhead)
    case startRun(StartRun)
    case stopRun
    case imu(Imu)
    case pose(Pose)
    case marker(Marker)
}

public enum RacerMessage: Equatable, Sendable {
    case hello(Hello)
    case state(StateMessage)
    case runPreset(RunPreset)
    case runStatus(RunStatus)
    case mapPose(MapPose)
    case pilotView(PilotView)
    case wheelCalibration(WheelCalibration)
    case error(ErrorMessage)
}

/// Text or a frame that is not a valid message of the expected kind, or a message that
/// cannot be encoded because a number is not finite.
public struct WireError: Error, Equatable, LocalizedError {
    public let reason: String

    public init(_ reason: String) {
        self.reason = reason
    }

    public var errorDescription: String? {
        reason
    }
}

/// What the racer accepts as a run label: `[a-z0-9_-]{1,40}`.
public enum RunLabel {
    public static let maxLength = 40

    public static func isValid(_ label: String) -> Bool {
        (1 ... maxLength).contains(label.unicodeScalars.count) && label.unicodeScalars.allSatisfy { scalar in
            ("a" ... "z").contains(scalar) || ("0" ... "9").contains(scalar) || scalar == "_" || scalar == "-"
        }
    }
}
