@preconcurrency import AVFoundation
import CoreImage
import CoreImage.CIFilterBuiltins
import UIKit

/// The back ultra-wide camera (0.5×), or the wide camera on a phone without one, through
/// `AVCaptureSession`. Pictures keep the sensor's landscape orientation whichever way the
/// phone is turned, so every picture of a stand frames the track the same way.
public struct DeviceOverheadCamera: OverheadCamera {
    public init() {}

    public func pictures() -> AsyncThrowingStream<OverheadPicture, any Error> {
        AsyncThrowingStream(bufferingPolicy: .bufferingNewest(1)) { continuation in
            let capture = OverheadCaptureSession(
                deliver: { continuation.yield($0) },
                fail: { continuation.finish(throwing: $0) },
            )
            continuation.onTermination = { _ in capture.stop() }
            capture.start()
        }
    }
}

/// Owns one capture session. Configuration, start and stop run in order on `sessionQueue`;
/// pictures are scaled and encoded on `outputQueue`, which drops camera frames that arrive
/// while it is busy.
private final class OverheadCaptureSession: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate,
    @unchecked Sendable
{
    private let session = AVCaptureSession()
    private let sessionQueue = DispatchQueue(label: "FeatureOverhead.session")
    private let outputQueue = DispatchQueue(label: "FeatureOverhead.output")
    private let context = CIContext()
    private let deliver: @Sendable (OverheadPicture) -> Void
    private let fail: @Sendable (OverheadCameraError) -> Void
    /// Only touched on `sessionQueue`.
    private var isStopped = false
    /// Only touched on `outputQueue`.
    private var lastTaken: CMTime?

    init(
        deliver: @escaping @Sendable (OverheadPicture) -> Void,
        fail: @escaping @Sendable (OverheadCameraError) -> Void,
    ) {
        self.deliver = deliver
        self.fail = fail
    }

    func start() {
        if AVCaptureDevice.authorizationStatus(for: .video) == .notDetermined {
            sessionQueue.suspend()
            AVCaptureDevice.requestAccess(for: .video) { [sessionQueue] _ in sessionQueue.resume() }
        }
        sessionQueue.async { [self] in
            guard !isStopped else { return }
            guard AVCaptureDevice.authorizationStatus(for: .video) == .authorized else {
                fail(.cameraDenied)
                return
            }
            do throws(OverheadCameraError) {
                try configure()
            } catch {
                fail(error)
                return
            }
            session.startRunning()
        }
    }

    func stop() {
        sessionQueue.async { [self] in
            isStopped = true
            session.stopRunning()
        }
    }

    private func configure() throws(OverheadCameraError) {
        guard let device = AVCaptureDevice.default(.builtInUltraWideCamera, for: .video, position: .back)
            ?? AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back)
        else { throw .noCamera }
        session.beginConfiguration()
        defer { session.commitConfiguration() }
        guard let input = try? AVCaptureDeviceInput(device: device), session.canAddInput(input) else {
            throw .cannotCapture
        }
        session.addInput(input)
        // The 16:9 presets crop the 4:3 sensor top and bottom; from a stand that is a quarter
        // of the track lost, so take a full-sensor format where the camera has one.
        if let format = Self.fullSensorFormat(device), (try? device.lockForConfiguration()) != nil {
            session.sessionPreset = .inputPriority
            device.activeFormat = format
            device.unlockForConfiguration()
        } else {
            session.sessionPreset = session.canSetSessionPreset(.hd1920x1080) ? .hd1920x1080 : .high
        }
        let output = AVCaptureVideoDataOutput()
        output.alwaysDiscardsLateVideoFrames = true
        output.setSampleBufferDelegate(self, queue: outputQueue)
        guard session.canAddOutput(output) else { throw .cannotCapture }
        session.addOutput(output)
    }

    /// The smallest 4:3 format at least 1440 wide that runs at 30 fps: more pixels only cost
    /// scaling time, since pictures go out 960 on the long side.
    private static func fullSensorFormat(_ device: AVCaptureDevice) -> AVCaptureDevice.Format? {
        device.formats
            .filter { format in
                let size = CMVideoFormatDescriptionGetDimensions(format.formatDescription)
                return size.width * 3 == size.height * 4 && size.width >= 1440
                    && format.videoSupportedFrameRateRanges.contains { $0.maxFrameRate >= 30 }
            }
            .min { CMVideoFormatDescriptionGetDimensions($0.formatDescription).width
                < CMVideoFormatDescriptionGetDimensions($1.formatDescription).width
            }
    }

    func captureOutput(
        _: AVCaptureOutput,
        didOutput sampleBuffer: CMSampleBuffer,
        from _: AVCaptureConnection,
    ) {
        let taken = sampleBuffer.presentationTimeStamp
        // A little under the interval, so a 30 fps camera gives every third frame rather
        // than every fourth when timestamps jitter.
        if let lastTaken, (taken - lastTaken).seconds < 0.9 / OverheadCapture.picturesPerSecond { return }
        guard let pixels = sampleBuffer.imageBuffer else { return }
        let age = (CMClockGetTime(CMClockGetHostTimeClock()) - taken).seconds
        let takenAt = Date.now.timeIntervalSince1970 - (age.isFinite ? max(age, 0) : 0)
        lastTaken = taken

        let frame = CIImage(cvPixelBuffer: pixels)
        let scale = OverheadCapture.longSide / max(frame.extent.width, frame.extent.height)
        let filter = CIFilter.lanczosScaleTransform()
        filter.inputImage = frame
        filter.scale = Float(scale)
        filter.aspectRatio = 1
        guard let scaled = filter.outputImage else { return }
        let size = CGRect(
            x: scaled.extent.minX,
            y: scaled.extent.minY,
            width: (frame.extent.width * scale).rounded(),
            height: (frame.extent.height * scale).rounded(),
        )
        guard let image = context.createCGImage(scaled, from: size), let jpeg = OverheadCapture.jpeg(image) else {
            return
        }
        deliver(OverheadPicture(jpeg: jpeg, takenAt: takenAt, preview: UIImage(cgImage: image)))
    }
}
