import RacingMotion
import RacingWire
import Testing

struct YawRateTests {
    private func imu(gyro: SIMD3<Double>, gravity: SIMD3<Double>) -> Imu {
        Imu(t: 0, gyro: gyro, accel: .zero, gravity: gravity)
    }

    @Test func `flat on its back, turning left is positive`() {
        // Screen up: gravity points out of the back, along -z; counter-clockwise from above is +z.
        #expect(imu(gyro: SIMD3(0, 0, 0.5), gravity: SIMD3(0, 0, -9.8)).yawRate == 0.5)
    }

    @Test func `upright in portrait, yaw is about the phone's y axis`() {
        // Gravity along -y; turning left seen from above is rotation about +y.
        let yawRate = imu(gyro: SIMD3(0.1, 0.3, 0.2), gravity: SIMD3(0, -9.8, 0)).yawRate
        #expect(abs((yawRate ?? 0) - 0.3) < 1e-12)
    }

    @Test func `unknown without gravity`() {
        #expect(imu(gyro: SIMD3(0, 0, 1), gravity: .zero).yawRate == nil)
    }
}

@MainActor
@Suite(.timeLimit(.minutes(1)))
struct MotionStreamTests {
    @Test func `streams samples as imu messages while running`() async {
        let stream = MotionStream(source: SimulatedMotionSource(), rate: 100)
        var received: [ClientMessage] = []
        let running = Task {
            await stream.run { received.append($0) }
        }
        while received.count < 5 {
            await Task.yield()
            try? await Task.sleep(for: .milliseconds(10))
        }
        #expect(stream.isRunning)
        #expect(stream.yawRate != nil)
        #expect(received.allSatisfy { if case .imu = $0 { true } else { false } })

        running.cancel()
        await running.value
        #expect(!stream.isRunning)
        #expect(stream.yawRate == nil)
    }
}
