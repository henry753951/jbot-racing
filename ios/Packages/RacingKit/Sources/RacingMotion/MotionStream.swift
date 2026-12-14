import Observation
import RacingWire

public extension Imu {
    /// Rotation rate about the vertical in rad/s, counter-clockwise seen from above
    /// positive: the gyro projected on the up direction, which is against gravity. Nil
    /// while gravity is unknown.
    var yawRate: Double? {
        let length = (gravity * gravity).sum().squareRoot()
        guard length > 0 else { return nil }
        return -(gyro * gravity).sum() / length
    }
}

/// The phone as a motion sensor for the racer: samples at `rate` while `run` runs, with
/// a slower readout for the screen.
@MainActor
@Observable
public final class MotionStream {
    /// Rotation about the vertical in rad/s, updated at about 10 Hz; nil while not running.
    public private(set) var yawRate: Double?
    public private(set) var isRunning = false
    public let rate: Double

    @ObservationIgnored private let source: any MotionSource

    public init(source: any MotionSource, rate: Double = 50) {
        self.source = source
        self.rate = rate
    }

    public var isAvailable: Bool {
        source.isAvailable
    }

    /// Hands every sample to `send` until the calling task is cancelled.
    public func run(send: @MainActor (ClientMessage) -> Void) async {
        isRunning = true
        defer {
            isRunning = false
            yawRate = nil
        }
        let readoutEvery = max(1, Int(rate / 10))
        var count = 0
        for await imu in source.samples(rate: rate) {
            send(.imu(imu))
            if count % readoutEvery == 0 {
                yawRate = imu.yawRate
            }
            count += 1
        }
    }
}
