import CoreGraphics
import Foundation
import UIKit

/// A drawn test picture in place of a camera, for the simulator and previews: a grey poster
/// with an oval road and a robot dot going round it, at the real camera's rate and size.
public struct SimulatedOverheadCamera: OverheadCamera {
    public init() {}

    public func pictures() -> AsyncThrowingStream<OverheadPicture, any Error> {
        AsyncThrowingStream(bufferingPolicy: .bufferingNewest(1)) { continuation in
            let drawing = Task {
                let started = ContinuousClock.now
                while !Task.isCancelled {
                    if let picture = await Self.draw(at: (ContinuousClock.now - started) / .seconds(1)) {
                        continuation.yield(picture)
                    }
                    try? await Task.sleep(for: .seconds(1 / OverheadCapture.picturesPerSecond))
                }
                continuation.finish()
            }
            continuation.onTermination = { _ in drawing.cancel() }
        }
    }

    @concurrent
    private static func draw(at seconds: Double) async -> OverheadPicture? {
        let width = Int(OverheadCapture.longSide)
        let height = width * 3 / 4
        guard let context = CGContext(
            data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
            space: CGColorSpace(name: CGColorSpace.sRGB) ?? CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue,
        ) else { return nil }
        let bounds = CGRect(x: 0, y: 0, width: width, height: height)
        context.setFillColor(gray: 0.35, alpha: 1)
        context.fill(bounds)
        context.setFillColor(gray: 0.92, alpha: 1)
        context.fill(bounds.insetBy(dx: 80, dy: 60))
        let road = bounds.insetBy(dx: 180, dy: 150)
        context.setStrokeColor(gray: 0.1, alpha: 1)
        context.setLineWidth(36)
        context.strokeEllipse(in: road)
        let angle = seconds * 0.8
        let robot = CGPoint(x: road.midX + road.width / 2 * cos(angle), y: road.midY + road.height / 2 * sin(angle))
        context.setFillColor(red: 0.95, green: 0.55, blue: 0.1, alpha: 1)
        context.fillEllipse(in: CGRect(x: robot.x - 22, y: robot.y - 22, width: 44, height: 44))
        guard let image = context.makeImage(), let jpeg = OverheadCapture.jpeg(image) else { return nil }
        return OverheadPicture(
            jpeg: jpeg,
            takenAt: Date.now.timeIntervalSince1970,
            preview: UIImage(cgImage: image),
        )
    }
}
