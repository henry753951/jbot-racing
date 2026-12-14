import RacingWire

public extension Drive {
    /// Wheel duty for a stick: `throttle` forward and `turn` to the right, each in [-1, 1].
    /// The throttle is bent by `throttleExpo` in [0, 1] (see `throttleCurve`) so light pushes
    /// drive slowly. The turn is squared, keeping its sign, so small deflections steer finely,
    /// and weighted by `turnWeight` in [0, 1] against the throttle. Mixes to left = throttle +
    /// turn and right = throttle - turn, divides both by the larger magnitude when it exceeds 1
    /// so the turn survives full throttle, then scales by `scale` in [0, 1].
    init(throttle: Double, turn: Double, scale: Double, turnWeight: Double = 1, throttleExpo: Double = 0) {
        let throttle = Self.throttleCurve(throttle, expo: throttleExpo)
        let turn = min(max(turn, -1), 1)
        let steering = turn * abs(turn) * min(max(turnWeight, 0), 1)
        let left = throttle + steering
        let right = throttle - steering
        let factor = min(max(scale, 0), 1) / max(1, abs(left), abs(right))
        self.init(left: left * factor, right: right * factor)
    }

    /// The throttle a stick deflection in [-1, 1] asks for: sign(t) · ((1 − e)|t| + e|t|³)
    /// with `expo` e clamped to [0, 1]. Linear at 0; at 1 a half push gives an eighth. Full
    /// deflection always gives full throttle.
    static func throttleCurve(_ deflection: Double, expo: Double) -> Double {
        let deflection = min(max(deflection, -1), 1)
        let expo = min(max(expo, 0), 1)
        let magnitude = abs(deflection)
        let bent = (1 - expo) * magnitude + expo * magnitude * magnitude * magnitude
        return deflection < 0 ? -bent : bent
    }
}

/// How the drive screen takes a person's driving: one stick for both, or throttle and
/// steering on separate controls, one per thumb.
public enum DriveLayout: String, CaseIterable, Identifiable, Sendable {
    case stick
    case split

    public var id: Self {
        self
    }
}

/// Repeats the stick's drive while it is held, since the racer stops the motors when
/// drives stop arriving, and ends with one explicit stop.
@MainActor
public final class DriveSender {
    private let interval: Duration
    private let clock: any Clock<Duration>
    private let send: @MainActor (Drive) -> Void
    private var drive = Drive.stop
    private var repeating: Task<Void, Never>?

    /// `interval` must stay well under the racer's command timeout.
    public init(
        interval: Duration = .milliseconds(50),
        clock: any Clock<Duration> = ContinuousClock(),
        send: @escaping @MainActor (Drive) -> Void,
    ) {
        self.interval = interval
        self.clock = clock
        self.send = send
    }

    public var isSending: Bool {
        repeating != nil
    }

    /// Sends `drive` now if nothing is being sent yet, and then every `interval`; while
    /// already sending, the next repeat carries it.
    public func hold(_ drive: Drive) {
        self.drive = drive
        guard repeating == nil else { return }
        repeating = Task { [weak self, clock, interval] in
            while !Task.isCancelled, let self {
                send(self.drive)
                do {
                    try await clock.sleep(for: interval)
                } catch {
                    return
                }
            }
        }
    }

    /// Stops repeating and sends one stop. Does nothing while not sending, so callers can
    /// release on every reason to stop (stick let go, app backgrounded, connection lost).
    public func release() {
        guard let repeating else { return }
        repeating.cancel()
        self.repeating = nil
        drive = .stop
        send(.stop)
    }
}
