/// Exponential backoff between connection attempts.
public struct ReconnectPolicy: Sendable {
    public var initialDelay: Duration
    public var maxDelay: Duration

    public init(initialDelay: Duration = .milliseconds(500), maxDelay: Duration = .seconds(10)) {
        precondition(initialDelay > .zero && maxDelay >= initialDelay)
        self.initialDelay = initialDelay
        self.maxDelay = maxDelay
    }

    /// Delay before the next attempt after `failures` consecutive failures (1 or more).
    public func delay(afterFailures failures: Int) -> Duration {
        precondition(failures >= 1)
        let doublings = min(failures - 1, 30)
        return min(initialDelay * (1 << doublings), maxDelay)
    }
}
