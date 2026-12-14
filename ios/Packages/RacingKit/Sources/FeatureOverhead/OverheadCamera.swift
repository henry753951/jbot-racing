import Foundation
import ImageIO
import UIKit
import UniformTypeIdentifiers

/// One picture of the track from above, ready to send.
public struct OverheadPicture: Sendable {
    /// At most `OverheadCapture.longSide` pixels on its long side, at
    /// `OverheadCapture.jpegQuality`.
    public let jpeg: Data
    /// The phone's Unix time in seconds when the camera took it.
    public let takenAt: Double
    /// The same picture, decoded, for showing what is sent.
    public let preview: UIImage
}

public enum OverheadCameraError: Error, Equatable, LocalizedError {
    case cameraDenied
    case noCamera
    case cannotCapture

    public var errorDescription: String? {
        switch self {
        case .cameraDenied: String(localized: "Camera access is off for JBot Racing. Turn it on in Settings.")
        case .noCamera: String(localized: "This device has no back camera.")
        case .cannotCapture: String(localized: "The camera could not start.")
        }
    }
}

/// A phone camera looking down on the track. `DeviceOverheadCamera` on devices,
/// `SimulatedOverheadCamera` in the simulator and previews.
public protocol OverheadCamera: Sendable {
    /// Asks for camera access if the user has not decided yet, then takes about
    /// `OverheadCapture.picturesPerSecond` pictures, scaled and encoded off the main actor,
    /// until the consumer stops iterating; then releases the camera. Keeps only the newest
    /// picture for a slow consumer. Throws `OverheadCameraError`.
    func pictures() -> AsyncThrowingStream<OverheadPicture, any Error>
}

/// What every overhead picture is: about 60–100 kB each at the rate below, so a phone on
/// Wi-Fi keeps up and the racer can record them beside its own camera.
public enum OverheadCapture {
    public static let picturesPerSecond = 10.0
    public static let longSide: CGFloat = 960
    public static let jpegQuality = 0.6

    static func jpeg(_ image: CGImage) -> Data? {
        let data = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(data, UTType.jpeg.identifier as CFString, 1, nil)
        else { return nil }
        let options = [kCGImageDestinationLossyCompressionQuality: jpegQuality] as CFDictionary
        CGImageDestinationAddImage(destination, image, options)
        guard CGImageDestinationFinalize(destination) else { return nil }
        return data as Data
    }
}
