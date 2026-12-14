import CoreGraphics
import Foundation
import Observation
import RacingTracking
import RacingWire
import simd
import Testing

/// A camera 1 m above the floor looking straight down, image up towards world -z, with a
/// 1000 px focal length at the centre of a 1920 × 1440 image.
private let downward = PinholeCamera(
    transform: simd_double4x4(
        SIMD4(1, 0, 0, 0),
        SIMD4(0, 0, -1, 0),
        SIMD4(0, 1, 0, 0),
        SIMD4(0, 1, 0, 1),
    ),
    intrinsics: simd_double3x3(SIMD3(1000, 0, 0), SIMD3(0, 1000, 0), SIMD3(960, 720, 1)),
)
private let imageSize = CGSize(width: 1920, height: 1440)
private let floor = HorizontalPlane(transform: matrix_identity_double4x4)

/// Where `downward` sees a floor point, as Vision reports it: normalized, origin bottom-left.
private func visionPoint(_ world: SIMD3<Double>) -> CGPoint {
    let pixel = SIMD2(960 + 1000 * world.x, 720 + 1000 * world.z)
    return CGPoint(x: pixel.x / imageSize.width, y: 1 - pixel.y / imageSize.height)
}

private func isClose(_ a: SIMD3<Double>, _ b: SIMD3<Double>) -> Bool {
    simd_distance(a, b) < 1e-9
}

struct MarkerGeometryTests {
    @Test func `places the corners of a code back on the floor in printed order`() throws {
        // A code turned a quarter turn in the image: its printed top-left is at the
        // image's bottom-left. Vision names corners after the code, so the order must hold.
        let printed = [SIMD3(-0.05, 0, 0.05), SIMD3(-0.05, 0, -0.05), SIMD3(0.05, 0, -0.05), SIMD3(0.05, 0, 0.05)]
        let pixels = MarkerCorners.pixels(
            topLeft: visionPoint(printed[0]),
            topRight: visionPoint(printed[1]),
            bottomRight: visionPoint(printed[2]),
            bottomLeft: visionPoint(printed[3]),
            imageSize: imageSize,
        )
        let corners = pixels.compactMap { downward.hit(pixel: $0, on: [floor]) }
        try #require(corners.count == 4)
        for (corner, expected) in zip(corners, printed) {
            #expect(isClose(corner, expected))
        }
    }

    @Test func `flips Vision's bottom-left origin into pixels`() {
        let pixels = MarkerCorners.pixels(
            topLeft: CGPoint(x: 0, y: 1),
            topRight: CGPoint(x: 1, y: 1),
            bottomRight: CGPoint(x: 1, y: 0),
            bottomLeft: CGPoint(x: 0, y: 0),
            imageSize: CGSize(width: 100, height: 50),
        )
        #expect(pixels == [SIMD2(0, 0), SIMD2(100, 0), SIMD2(100, 50), SIMD2(0, 50)])
    }

    @Test func `a ray that never reaches a plane misses`() {
        let raised = HorizontalPlane(transform: simd_double4x4(
            SIMD4(1, 0, 0, 0), SIMD4(0, 1, 0, 0), SIMD4(0, 0, 1, 0), SIMD4(0, 2, 0, 1),
        ))
        // The plane is above a camera that looks down.
        #expect(downward.hit(pixel: SIMD2(960, 720), on: [raised]) == nil)
        #expect(downward.hit(pixel: SIMD2(960, 720), on: []) == nil)
    }

    @Test func `the nearest plane wins`() throws {
        let table = HorizontalPlane(transform: simd_double4x4(
            SIMD4(1, 0, 0, 0), SIMD4(0, 1, 0, 0), SIMD4(0, 0, 1, 0), SIMD4(0, 0.6, 0, 1),
        ))
        let hit = try #require(downward.hit(pixel: SIMD2(960, 720), on: [floor, table]))
        #expect(isClose(hit, SIMD3(0, 0.6, 0)))
    }

    @Test func `device orientation turns the camera's axes into CoreMotion's`() {
        let orientation = DeviceFrame.orientation(cameraTransform: downward.transform)
        // The device's z, out of the screen, is the camera's z: up for a camera looking down.
        #expect(isClose(orientation.act(SIMD3(0, 0, 1)), SIMD3(0, 1, 0)))
        // The device's top (+y) is opposite the camera's x, which runs toward the bottom of the phone.
        #expect(isClose(orientation.act(SIMD3(0, 1, 0)), SIMD3(-1, 0, 0)))
    }
}

@MainActor
@Suite(.timeLimit(.minutes(1)))
struct SimulatedTrackingSessionTests {
    /// Suspends until `condition` holds, re-checking whenever observed state changes.
    private func waitUntil(_ condition: @escaping @MainActor () -> Bool) async {
        for await satisfied in Observations(condition) where satisfied {
            return
        }
    }

    @Test func `drives the state the panel shows, and clears it when stopped`() async {
        let session = SimulatedTrackingSession(initializing: .milliseconds(100))
        #expect(session.state == .off)
        var sent: [ClientMessage] = []
        let running = Task { await session.run { sent.append($0) } }

        await waitUntil { session.quality == .limited(.initializing) }
        #expect(session.state == .running)
        await waitUntil { session.quality == .normal }
        await waitUntil { !session.visibleMarkers.isEmpty }
        #expect(session.visibleMarkers.allSatisfy { $0.hasPrefix("sim-") })
        await waitUntil { session.poseRate > 20 }

        let poses = sent.compactMap { if case let .pose(pose) = $0 { pose } else { nil } }
        #expect(poses.first?.tracking == .limited)
        #expect(poses.last?.tracking == .normal)
        let markers = sent.compactMap { if case let .marker(marker) = $0 { marker } else { nil } }
        #expect(markers.allSatisfy { $0.symbology == .dataMatrix && $0.corners.count == 4 })

        running.cancel()
        await running.value
        #expect(session.state == .off)
        #expect(session.quality == nil)
        #expect(session.poseRate == 0)
        #expect(session.visibleMarkers.isEmpty)
    }
}
