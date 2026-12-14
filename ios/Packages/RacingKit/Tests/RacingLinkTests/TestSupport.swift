import Foundation
import Observation
import RacingLink
import Synchronization
import Testing

/// Connects `link` and returns the racer side once connected.
@MainActor
func connectedRacer(_ link: RacerLink, _ transport: InMemoryTransport) async throws -> RacerPeer {
    try link.connect(to: #require(RacerAddress("racer.test")))
    var peers = transport.peers.makeAsyncIterator()
    let racer = try #require(await peers.next())
    await waitUntil { link.state == .connected }
    return racer
}

/// Suspends until `condition` holds, re-checking whenever observed state changes.
@MainActor
func waitUntil(_ condition: @escaping @MainActor () -> Bool) async {
    for await satisfied in Observations(condition) where satisfied {
        return
    }
}

/// A clock that only moves when told to. `sleeps` yields each time a sleeper starts
/// waiting, so a test can advance only once the code under test is asleep.
final class ManualClock: Clock {
    struct Instant: InstantProtocol {
        var offset: Duration

        func advanced(by duration: Duration) -> Instant {
            Instant(offset: offset + duration)
        }

        func duration(to other: Instant) -> Duration {
            other.offset - offset
        }

        static func < (lhs: Instant, rhs: Instant) -> Bool {
            lhs.offset < rhs.offset
        }
    }

    private struct Sleeper {
        let deadline: Instant
        let continuation: CheckedContinuation<Void, any Error>
    }

    private struct State {
        var now = Instant(offset: .zero)
        var sleepers: [UUID: Sleeper] = [:]
    }

    let sleeps: AsyncStream<Void>
    private let started: AsyncStream<Void>.Continuation
    private let state = Mutex(State())

    init() {
        (sleeps, started) = AsyncStream.makeStream(of: Void.self)
    }

    var now: Instant {
        state.withLock(\.now)
    }

    var minimumResolution: Duration {
        .zero
    }

    func sleep(until deadline: Instant, tolerance _: Duration?) async throws {
        let id = UUID()
        try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, any Error>) in
                let outcome: Result<Void, any Error>? = state.withLock { state in
                    if Task.isCancelled { return .failure(CancellationError()) }
                    if deadline <= state.now { return .success(()) }
                    state.sleepers[id] = Sleeper(deadline: deadline, continuation: continuation)
                    return nil
                }
                if let outcome {
                    continuation.resume(with: outcome)
                } else {
                    started.yield()
                }
            }
        } onCancel: {
            state.withLock { $0.sleepers.removeValue(forKey: id) }?.continuation.resume(throwing: CancellationError())
        }
    }

    func advance(by duration: Duration) {
        let due = state.withLock { state in
            state.now = state.now.advanced(by: duration)
            let due = state.sleepers.filter { $0.value.deadline <= state.now }
            for id in due.keys {
                state.sleepers.removeValue(forKey: id)
            }
            return due.values.map(\.continuation)
        }
        for continuation in due {
            continuation.resume()
        }
    }
}
