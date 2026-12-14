import CoreVideo
import os
import RacingWire
import Vision

/// Finds printed codes in one camera image and places them on the floor.
enum MarkerDetector {
    private static let logger = Logger(subsystem: "RacingTracking", category: "Markers")

    /// Codes of the supported symbologies with a string payload whose four corners all
    /// hit one of `planes`; a code with any corner off every plane is dropped. Runs Vision
    /// synchronously, so call it off the main actor.
    static func detect(
        in image: CVReadOnlyPixelBuffer,
        imageSize: CGSize,
        camera: PinholeCamera,
        planes: [HorizontalPlane],
        t: Double,
    ) -> [Marker] {
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.dataMatrix, .qr, .aztec]
        do {
            try image.withUnsafeBuffer { buffer in
                // The captured image in its native sensor orientation, which the intrinsics describe.
                try VNImageRequestHandler(cvPixelBuffer: buffer, orientation: .up).perform([request])
            }
        } catch {
            logger.error("Barcode detection failed: \(error.localizedDescription)")
            return []
        }
        return (request.results ?? []).compactMap { observation in
            guard let payload = observation.payloadStringValue,
                  let symbology = MarkerSymbology(observation.symbology) else { return nil }
            let pixels = MarkerCorners.pixels(
                topLeft: observation.topLeft,
                topRight: observation.topRight,
                bottomRight: observation.bottomRight,
                bottomLeft: observation.bottomLeft,
                imageSize: imageSize,
            )
            let corners = pixels.compactMap { camera.hit(pixel: $0, on: planes) }
            guard corners.count == 4 else { return nil }
            return Marker(t: t, payload: payload, symbology: symbology, corners: corners)
        }
    }
}

extension MarkerSymbology {
    init?(_ symbology: VNBarcodeSymbology) {
        switch symbology {
        case .dataMatrix: self = .dataMatrix
        case .qr: self = .qr
        case .aztec: self = .aztec
        default: return nil
        }
    }
}
