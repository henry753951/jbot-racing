import CoreGraphics
import simd

/// A pinhole camera in ARKit's conventions: `transform` takes camera coordinates (+x along
/// the sensor's long side, +y up in the sensor's landscape orientation, looking along
/// -z) to world coordinates; `intrinsics` are in pixels of the captured image, whose
/// origin is its top-left corner with y down.
public struct PinholeCamera: Sendable {
    public var transform: simd_double4x4
    public var intrinsics: simd_double3x3

    public init(transform: simd_double4x4, intrinsics: simd_double3x3) {
        self.transform = transform
        self.intrinsics = intrinsics
    }

    public var position: SIMD3<Double> {
        SIMD3(transform.columns.3.x, transform.columns.3.y, transform.columns.3.z)
    }

    /// The world direction, not normalized, of the ray through `pixel`.
    public func direction(throughPixel pixel: SIMD2<Double>) -> SIMD3<Double> {
        let focal = SIMD2(intrinsics.columns.0.x, intrinsics.columns.1.y)
        let centre = SIMD2(intrinsics.columns.2.x, intrinsics.columns.2.y)
        let offset = (pixel - centre) / focal
        let camera = SIMD4(offset.x, -offset.y, -1, 0)
        let world = transform * camera
        return SIMD3(world.x, world.y, world.z)
    }

    /// Where the ray through `pixel` first meets one of `planes` in front of the camera,
    /// or nil when it meets none.
    public func hit(pixel: SIMD2<Double>, on planes: [HorizontalPlane]) -> SIMD3<Double>? {
        let origin = position
        let direction = direction(throughPixel: pixel)
        return planes
            .compactMap { $0.distance(from: origin, along: direction) }
            .min()
            .map { origin + $0 * direction }
    }
}

/// A detected horizontal plane, unbounded, as ARKit's `.existingPlaneInfinite` raycasts
/// treat it: through the anchor's origin, normal along the anchor's +y.
public struct HorizontalPlane: Sendable, Equatable {
    public var point: SIMD3<Double>
    public var normal: SIMD3<Double>

    public init(transform: simd_double4x4) {
        point = SIMD3(transform.columns.3.x, transform.columns.3.y, transform.columns.3.z)
        normal = simd_normalize(SIMD3(transform.columns.1.x, transform.columns.1.y, transform.columns.1.z))
    }

    /// The ray parameter at which `origin + t * direction` meets the plane, when positive.
    func distance(from origin: SIMD3<Double>, along direction: SIMD3<Double>) -> Double? {
        let facing = simd_dot(direction, normal)
        guard abs(facing) > 1e-9 else { return nil }
        let t = simd_dot(point - origin, normal) / facing
        return t > 0 ? t : nil
    }
}

/// Vision's barcode corners in pixels of the captured image.
public enum MarkerCorners {
    /// Vision reports corners normalized to the image with the origin at its bottom-left.
    /// This flips them into pixels (origin top-left, y down) and keeps Vision's names, in
    /// the order top-left, top-right, bottom-right, bottom-left. That is the code as
    /// printed only if Vision names corners after the code's own orientation rather than
    /// the image's, which is not yet checked with a rotated code on a phone.
    public static func pixels(
        topLeft: CGPoint,
        topRight: CGPoint,
        bottomRight: CGPoint,
        bottomLeft: CGPoint,
        imageSize: CGSize,
    ) -> [SIMD2<Double>] {
        [topLeft, topRight, bottomRight, bottomLeft].map { point in
            SIMD2(Double(point.x * imageSize.width), Double((1 - point.y) * imageSize.height))
        }
    }
}

public enum DeviceFrame {
    /// Takes CoreMotion device coordinates (x right and y up in portrait, z out of the
    /// screen) to ARKit camera coordinates, whose x runs from the front camera toward the
    /// bottom of the phone. Compose it after the camera's orientation to get the
    /// device's, which is the frame the IMU samples are in.
    public static let toCamera = simd_quatd(angle: .pi / 2, axis: SIMD3(0, 0, 1))

    /// The device orientation in the world for a camera `transform` (camera to world).
    public static func orientation(cameraTransform transform: simd_double4x4) -> simd_quatd {
        let rotation = simd_double3x3(
            SIMD3(transform.columns.0.x, transform.columns.0.y, transform.columns.0.z),
            SIMD3(transform.columns.1.x, transform.columns.1.y, transform.columns.1.z),
            SIMD3(transform.columns.2.x, transform.columns.2.y, transform.columns.2.z),
        )
        return simd_normalize(simd_quatd(rotation) * toCamera)
    }
}

extension simd_double4x4 {
    init(converting matrix: simd_float4x4) {
        self.init(
            SIMD4<Double>(matrix.columns.0),
            SIMD4<Double>(matrix.columns.1),
            SIMD4<Double>(matrix.columns.2),
            SIMD4<Double>(matrix.columns.3),
        )
    }
}

extension simd_double3x3 {
    init(converting matrix: simd_float3x3) {
        self.init(SIMD3<Double>(matrix.columns.0), SIMD3<Double>(matrix.columns.1), SIMD3<Double>(matrix.columns.2))
    }
}
