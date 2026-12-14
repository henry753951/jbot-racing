import Observation
import RacingWire

public enum TrackingSessionState: Equatable, Sendable {
    /// Not running; the camera is free.
    case off
    case starting
    case running
    /// The camera is unavailable for now, e.g. the app is in the background. Tracking
    /// resumes on its own, in the same world frame when ARKit can relocalize.
    case interrupted
    case cameraDenied
    /// This device cannot run world tracking.
    case unsupported
    case failed(String)
}

/// Why ARKit limits tracking, from `ARCamera.TrackingState.Reason`.
public enum LimitedReason: Equatable, Sendable {
    case initializing
    case excessiveMotion
    case insufficientFeatures
    case relocalizing
}

public enum TrackingQuality: Equatable, Sendable {
    case normal
    case limited(LimitedReason)
    case notAvailable

    /// How the `pose` message reports it.
    public var wire: PoseTracking {
        switch self {
        case .normal: .normal
        case .limited: .limited
        case .notAvailable: .notAvailable
        }
    }
}

/// The phone as a tracked camera: its pose in ARKit's world frame and the printed codes
/// it sees, in that same frame. `ARKitTrackingSession` on devices,
/// `SimulatedTrackingSession` in the simulator and previews.
@MainActor
public protocol TrackingSession: AnyObject, Observable, Sendable {
    var state: TrackingSessionState { get }
    /// Nil while not running.
    var quality: TrackingQuality? { get }
    /// Poses sent per second, measured over the last second; 0 while not running.
    var poseRate: Double { get }
    /// Payloads of the codes seen within the last second, sorted.
    var visibleMarkers: [String] { get }

    /// Asks for camera access if the user has not decided yet, runs world tracking and
    /// hands every `pose` (about 30 Hz) and `marker` (about 5 detection passes a second)
    /// to `send` until the calling task is cancelled; then releases the camera.
    func run(send: @escaping @MainActor (ClientMessage) -> Void) async
}

/// What the session shows about its output: the pose rate, refreshed once a second, and
/// the codes seen recently. Times are Unix seconds from the messages themselves.
struct TrackingReadout {
    static let window = 1.0

    private var poseTimes: [Double] = []
    private var lastSeen: [String: Double] = [:]
    private var rateShownAt: Double?

    /// Records a pose; returns the rate to show when a second has passed since the last
    /// one was shown.
    mutating func recordPose(at t: Double) -> Double? {
        poseTimes.append(t)
        poseTimes.removeAll { $0 <= t - Self.window }
        guard let shownAt = rateShownAt else {
            rateShownAt = t
            return nil
        }
        guard t - shownAt >= Self.window else { return nil }
        rateShownAt = t
        return Double(poseTimes.count) / Self.window
    }

    mutating func recordMarker(_ payload: String, at t: Double) {
        lastSeen[payload] = t
    }

    /// Payloads seen within the window before `t`, sorted; older ones are forgotten.
    mutating func visibleMarkers(at t: Double) -> [String] {
        lastSeen = lastSeen.filter { $0.value > t - Self.window }
        return lastSeen.keys.sorted()
    }
}
