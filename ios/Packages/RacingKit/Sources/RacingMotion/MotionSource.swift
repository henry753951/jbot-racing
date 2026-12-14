import CoreMotion
import Foundation
import RacingWire

/// Produces device-motion samples as the racer's `imu` message. `CoreMotionSource` on
/// devices, `SimulatedMotionSource` in the simulator and previews.
public protocol MotionSource: Sendable {
    /// Whether this device can deliver samples at all.
    var isAvailable: Bool { get }

    /// Samples at about `rate` Hz until the consuming task is cancelled. One stream at a
    /// time; the phone has one motion sensor.
    func samples(rate: Double) -> AsyncStream<Imu>
}

/// CoreMotion device motion, converted to SI units: CoreMotion reports accelerations in
/// g. Sample times are mapped from CoreMotion's uptime clock to Unix time once per
/// stream, so they stay monotonic within it. `CMMotionManager` may be used from any
/// thread once configured; the source only starts and stops its updates.
public final class CoreMotionSource: MotionSource, @unchecked Sendable {
    /// Standard gravity, m/s² per g.
    static let standardGravity = 9.80665

    private let manager = CMMotionManager()
    private let queue: OperationQueue = {
        let queue = OperationQueue()
        queue.name = "RacingMotion.CoreMotion"
        queue.maxConcurrentOperationCount = 1
        queue.qualityOfService = .userInteractive
        return queue
    }()

    public init() {}

    public var isAvailable: Bool {
        manager.isDeviceMotionAvailable
    }

    public func samples(rate: Double) -> AsyncStream<Imu> {
        AsyncStream(bufferingPolicy: .bufferingNewest(Int(rate))) { continuation in
            let unixAtUptimeZero = Date.now.timeIntervalSince1970 - ProcessInfo.processInfo.systemUptime
            manager.deviceMotionUpdateInterval = 1 / rate
            manager.startDeviceMotionUpdates(to: queue) { motion, _ in
                guard let motion else { return }
                continuation.yield(Self.imu(motion, unixAtUptimeZero: unixAtUptimeZero))
            }
            continuation.onTermination = { [self] _ in
                manager.stopDeviceMotionUpdates()
            }
        }
    }

    private static func imu(_ motion: CMDeviceMotion, unixAtUptimeZero: TimeInterval) -> Imu {
        let rotation = motion.rotationRate
        let acceleration = motion.userAcceleration
        let gravity = motion.gravity
        return Imu(
            t: unixAtUptimeZero + motion.timestamp,
            gyro: SIMD3(rotation.x, rotation.y, rotation.z),
            accel: SIMD3(acceleration.x, acceleration.y, acceleration.z) * standardGravity,
            gravity: SIMD3(gravity.x, gravity.y, gravity.z) * standardGravity,
        )
    }
}

/// A phone lying flat, turning slowly back and forth, so the motion readout and the
/// stream to the racer can be seen working in the simulator.
public struct SimulatedMotionSource: MotionSource {
    public let isAvailable = true

    public init() {}

    public func samples(rate: Double) -> AsyncStream<Imu> {
        AsyncStream(bufferingPolicy: .bufferingNewest(1)) { continuation in
            let producer = Task {
                let clock = ContinuousClock()
                let start = clock.now
                let interval = Duration.seconds(1 / rate)
                var deadline = start
                while !Task.isCancelled {
                    let elapsed = (clock.now - start) / .seconds(1)
                    continuation.yield(Imu(
                        t: Date.now.timeIntervalSince1970,
                        gyro: SIMD3(0.02 * sin(3 * elapsed), 0.015 * cos(2 * elapsed), 0.8 * sin(elapsed * .pi / 4)),
                        accel: SIMD3(0.3 * cos(elapsed * .pi / 4), 0.05 * sin(5 * elapsed), 0),
                        gravity: SIMD3(0, 0, -CoreMotionSource.standardGravity),
                    ))
                    deadline = max(deadline.advanced(by: interval), clock.now)
                    do {
                        try await clock.sleep(until: deadline, tolerance: interval / 4)
                    } catch {
                        break
                    }
                }
                continuation.finish()
            }
            continuation.onTermination = { _ in producer.cancel() }
        }
    }
}
