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
    case record(RecordMessage)
    case video(Video)
    case imu(Imu)
    case pose(Pose)
    case marker(Marker)
}

public enum RacerMessage: Equatable, Sendable {
    case hello(Hello)
    case state(StateMessage)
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
