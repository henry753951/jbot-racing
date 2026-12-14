import ARKit
import AVFoundation
import Observation
import os
import RacingWire
import Synchronization

/// World tracking on the back camera: a gravity-aligned `ARSession` with horizontal plane
/// detection, created when `run` starts and paused when it ends, so the camera is used
/// only while the user wants tracking.
@MainActor
@Observable
public final class ARKitTrackingSession: TrackingSession {
    public private(set) var state = TrackingSessionState.off
    public private(set) var quality: TrackingQuality?
    public private(set) var poseRate = 0.0
    public private(set) var visibleMarkers: [String] = []

    @ObservationIgnored private var readout = TrackingReadout()
    @ObservationIgnored private let logger = Logger(subsystem: "RacingTracking", category: "Session")

    public init() {}

    public func run(send: @escaping @MainActor (ClientMessage) -> Void) async {
        guard ARWorldTrackingConfiguration.isSupported else {
            state = .unsupported
            return
        }
        state = .starting
        guard await Self.hasCameraAccess() else {
            state = .cameraDenied
            return
        }
        guard !Task.isCancelled else {
            state = .off
            return
        }
        let session = ARSession()
        let bridge = TrackingBridge()
        session.delegateQueue = DispatchQueue(label: "RacingTracking.ARSession", qos: .userInteractive)
        session.delegate = bridge
        let configuration = ARWorldTrackingConfiguration()
        configuration.worldAlignment = .gravity
        configuration.planeDetection = [.horizontal]
        session.run(configuration, options: [.resetTracking, .removeExistingAnchors])
        logger.info("Tracking started")
        state = .running
        defer {
            session.pause()
            logger.info("Tracking stopped")
            readout = TrackingReadout()
            state = .off
            quality = nil
            poseRate = 0
            visibleMarkers = []
        }
        for await event in bridge.events {
            switch event {
            case let .pose(pose, quality):
                send(.pose(pose))
                if quality != self.quality { self.quality = quality }
                if let rate = readout.recordPose(at: pose.t) { poseRate = rate }
                updateVisibleMarkers(at: pose.t)
            case let .markers(markers):
                for marker in markers {
                    send(.marker(marker))
                    readout.recordMarker(marker.payload, at: marker.t)
                }
            case .interrupted:
                state = .interrupted
            case .interruptionEnded:
                state = .running
            case let .failed(message):
                logger.error("Session failed: \(message)")
                state = .failed(message)
            }
        }
    }

    private func updateVisibleMarkers(at t: Double) {
        let visible = readout.visibleMarkers(at: t)
        if visible != visibleMarkers { visibleMarkers = visible }
    }

    private static func hasCameraAccess() async -> Bool {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized: true
        case .notDetermined: await AVCaptureDevice.requestAccess(for: .video)
        default: false
        }
    }
}

enum TrackingEvent: Sendable {
    case pose(Pose, TrackingQuality)
    case markers([Marker])
    case interrupted
    case interruptionEnded
    case failed(String)
}

/// The `ARSession` delegate. ARKit calls it on the session's delegate queue; it copies
/// what it needs out of each frame without keeping the frame, sends every other pose
/// (ARKit runs at 60 fps) and hands the newest frame to marker detection about five
/// times a second, never while a detection is still running.
final class TrackingBridge: NSObject, ARSessionDelegate, Sendable {
    static let poseInterval = 1.0 / 30
    static let detectionInterval = 0.2

    let events: AsyncStream<TrackingEvent>

    private struct State {
        var lastPoseAt = -Double.infinity
        var lastDetectionAt = -Double.infinity
        var isDetecting = false
    }

    private let state = Mutex(State())
    private let sink: AsyncStream<TrackingEvent>.Continuation
    /// ARFrame timestamps count seconds of system uptime.
    private let unixAtUptimeZero = Date.now.timeIntervalSince1970 - ProcessInfo.processInfo.systemUptime

    override init() {
        (events, sink) = AsyncStream.makeStream(of: TrackingEvent.self, bufferingPolicy: .bufferingNewest(64))
        super.init()
    }

    func session(_: ARSession, didUpdate frame: ARFrame) {
        let t = unixAtUptimeZero + frame.timestamp
        // Slack so 60 fps frames a hair early still count as every other one.
        let (sendsPose, detects) = state.withLock { state in
            let sendsPose = t - state.lastPoseAt >= Self.poseInterval - 0.005
            if sendsPose { state.lastPoseAt = t }
            let detects = !state.isDetecting && t - state.lastDetectionAt >= Self.detectionInterval
            if detects {
                state.isDetecting = true
                state.lastDetectionAt = t
            }
            return (sendsPose, detects)
        }
        let camera = PinholeCamera(
            transform: simd_double4x4(converting: frame.camera.transform),
            intrinsics: simd_double3x3(converting: frame.camera.intrinsics),
        )
        let quality = TrackingQuality(frame.camera.trackingState)
        if sendsPose {
            let orientation = DeviceFrame.orientation(cameraTransform: camera.transform)
            sink.yield(.pose(
                Pose(t: t, position: camera.position, orientation: orientation.vector, tracking: quality.wire),
                quality,
            ))
        }
        if detects {
            let image = CVReadOnlyPixelBuffer(unsafeBuffer: frame.capturedImage)
            let imageSize = frame.camera.imageResolution
            let planes = frame.anchors.compactMap { anchor -> HorizontalPlane? in
                guard let plane = anchor as? ARPlaneAnchor, plane.alignment == .horizontal else { return nil }
                return HorizontalPlane(transform: simd_double4x4(converting: plane.transform))
            }
            Task.detached(priority: .userInitiated) { [self] in
                let markers = planes.isEmpty ? [] :
                    MarkerDetector.detect(in: image, imageSize: imageSize, camera: camera, planes: planes, t: t)
                if !markers.isEmpty { sink.yield(.markers(markers)) }
                state.withLock { $0.isDetecting = false }
            }
        }
    }

    func session(_: ARSession, didFailWithError error: any Error) {
        sink.yield(.failed(error.localizedDescription))
    }

    func sessionWasInterrupted(_: ARSession) {
        sink.yield(.interrupted)
    }

    func sessionInterruptionEnded(_: ARSession) {
        sink.yield(.interruptionEnded)
    }

    /// Keeps the world frame across interruptions where ARKit can, so poses and markers
    /// before and after stay comparable.
    func sessionShouldAttemptRelocalization(_: ARSession) -> Bool {
        true
    }
}

extension TrackingQuality {
    init(_ state: ARCamera.TrackingState) {
        switch state {
        case .normal: self = .normal
        case .notAvailable: self = .notAvailable
        case .limited(.initializing): self = .limited(.initializing)
        case .limited(.excessiveMotion): self = .limited(.excessiveMotion)
        case .limited(.insufficientFeatures): self = .limited(.insufficientFeatures)
        case .limited(.relocalizing): self = .limited(.relocalizing)
        @unknown default: self = .limited(.initializing)
        }
    }
}
