import RacingWire

public extension Drive {
    /// Wheel duty for a stick: `throttle` forward and `turn` to the right, each in [-1, 1].
    /// Mixes to left = throttle + turn and right = throttle - turn, divides both by the
    /// larger magnitude when it exceeds 1 so the turn survives full throttle, then scales
    /// by `scale` in [0, 1].
    init(throttle: Double, turn: Double, scale: Double) {
        let throttle = min(max(throttle, -1), 1)
        let turn = min(max(turn, -1), 1)
        let left = throttle + turn
        let right = throttle - turn
        let factor = min(max(scale, 0), 1) / max(1, abs(left), abs(right))
        self.init(left: left * factor, right: right * factor)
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
