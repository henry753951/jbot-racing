import Foundation
import Observation
import RacingWire
import simd

/// A phone lying flat on a robot driving an ellipse over a poster with four codes on the
/// floor: limited while it initializes, then normal, seeing the codes within reach. For
/// the simulator, previews and tests.
@MainActor
@Observable
public final class SimulatedTrackingSession: TrackingSession {
    public private(set) var state = TrackingSessionState.off
    public private(set) var quality: TrackingQuality?
    public private(set) var poseRate = 0.0
    public private(set) var visibleMarkers: [String] = []

    @ObservationIgnored private let initializing: Duration
    @ObservationIgnored private let poseInterval: Duration
    @ObservationIgnored private let detectionInterval: Duration
    @ObservationIgnored private var readout = TrackingReadout()

    /// Printed codes on the floor plane y = 0: payload and centre. Each is 8 cm square and
    /// printed to be read from +z, so its top edge faces -z.
    static let codes: [(payload: String, centre: SIMD2<Double>)] = [
        ("sim-1", SIMD2(-1.2, -0.7)), ("sim-2", SIMD2(1.2, -0.7)),
        ("sim-3", SIMD2(1.2, 0.7)), ("sim-4", SIMD2(-1.2, 0.7)),
    ]
    static let codeSide = 0.08
    /// Codes within this horizontal distance of the phone are seen.
    static let reach = 0.9
    /// One lap of the ellipse, its half axes along x and z, and the phone's height.
    static let lap = 12.0
    static let path = SIMD2(1.1, 0.6)
    static let height = 0.12

    public init(
        initializing: Duration = .seconds(1),
        poseRate: Double = 30,
        detectionInterval: Duration = .milliseconds(200),
    ) {
        self.initializing = initializing
        poseInterval = .seconds(1 / poseRate)
        self.detectionInterval = detectionInterval
    }

    public func run(send: @escaping @MainActor (ClientMessage) -> Void) async {
        state = .running
        defer {
            readout = TrackingReadout()
            state = .off
            quality = nil
            poseRate = 0
            visibleMarkers = []
        }
        let clock = ContinuousClock()
        let start = clock.now
        var nextDetection = start
        var deadline = start
        while !Task.isCancelled {
            let elapsed = clock.now - start
            let t = Date.now.timeIntervalSince1970
            let quality: TrackingQuality = elapsed < initializing ? .limited(.initializing) : .normal
            let (position, heading) = Self.place(at: elapsed / .seconds(1))
            // Lying screen up: the device's +z is world +y, its top (+y) points along the heading.
            let orientation = simd_quatd(angle: heading, axis: SIMD3(0, 1, 0))
                * simd_quatd(angle: -.pi / 2, axis: SIMD3(1, 0, 0))
            send(.pose(Pose(t: t, position: position, orientation: orientation.vector, tracking: quality.wire)))
            if quality != self.quality { self.quality = quality }
            if let rate = readout.recordPose(at: t) { poseRate = rate }
            if quality == .normal, clock.now >= nextDetection {
                nextDetection = clock.now.advanced(by: detectionInterval)
                for marker in Self.markers(seenFrom: position, at: t) {
                    send(.marker(marker))
                    readout.recordMarker(marker.payload, at: t)
                }
            }
            let visible = readout.visibleMarkers(at: t)
            if visible != visibleMarkers { visibleMarkers = visible }
            deadline = max(deadline.advanced(by: poseInterval), clock.now)
            do {
                try await clock.sleep(until: deadline, tolerance: poseInterval / 4)
            } catch {
                return
            }
        }
    }

    /// Position on the ellipse `seconds` into the run, and the heading as a rotation about
    /// +y from -z, the direction of travel.
    static func place(at seconds: Double) -> (SIMD3<Double>, Double) {
        let phase = seconds / lap * 2 * .pi
        let position = SIMD3(path.x * cos(phase), height, path.y * sin(phase))
        let velocity = SIMD2(-path.x * sin(phase), path.y * cos(phase))
        return (position, atan2(-velocity.x, -velocity.y))
    }

    /// The codes within reach of `position`, corners as printed.
    static func markers(seenFrom position: SIMD3<Double>, at t: Double) -> [Marker] {
        let half = codeSide / 2
        return codes.compactMap { code in
            guard simd_distance(code.centre, SIMD2(position.x, position.z)) <= reach else { return nil }
            let (x, z) = (code.centre.x, code.centre.y)
            return Marker(t: t, payload: code.payload, symbology: .dataMatrix, corners: [
                SIMD3(x - half, 0, z - half), SIMD3(x + half, 0, z - half),
                SIMD3(x + half, 0, z + half), SIMD3(x - half, 0, z + half),
            ])
        }
    }
}
