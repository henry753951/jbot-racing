import Foundation

/// Opens WebSocket connections to the racer. `WebSocketTransport` is the production
/// implementation; tests supply an in-memory one.
public protocol RacerTransport: Sendable {
    /// Returns once the connection is open and ready to send.
    func connect(to address: RacerAddress) async throws -> any RacerConnection
}

/// One WebSocket message: JSON text, or a binary camera frame or overhead picture.
public enum SocketMessage: Equatable, Sendable {
    case text(String)
    case binary(Data)
}

/// One open connection to the racer.
public protocol RacerConnection: Sendable {
    /// Messages from the racer. Finishes when the racer closes the connection and throws
    /// when the connection fails.
    var incoming: AsyncThrowingStream<SocketMessage, any Error> { get }

    func send(_ message: SocketMessage) async throws

    func close()
}

public enum LinkError: Error, Equatable, LocalizedError {
    case openTimedOut
    case closedByRacer
    case racerStoppedResponding

    public var errorDescription: String? {
        switch self {
        case .openTimedOut: String(localized: "The racer did not respond in time.")
        case .closedByRacer: String(localized: "The racer closed the connection.")
        case .racerStoppedResponding: String(localized: "The racer stopped responding.")
        }
    }
}

/// `RacerTransport` over `URLSessionWebSocketTask`.
public struct WebSocketTransport: RacerTransport {
    private let session: URLSession
    private let openTimeout: Duration

    public init(session: URLSession = .shared, openTimeout: Duration = .seconds(5)) {
        self.session = session
        self.openTimeout = openTimeout
    }

    public func connect(to address: RacerAddress) async throws -> any RacerConnection {
        let task = session.webSocketTask(with: address.url)
        // URLSession refuses messages over 1 MiB by default; a high-resolution camera's
        // JPEG frames can be larger.
        task.maximumMessageSize = 16 * 1024 * 1024
        task.resume()
        let hello: URLSessionWebSocketTask.Message
        do {
            hello = try await firstMessage(of: task)
        } catch {
            task.cancel(with: .goingAway, reason: nil)
            throw error
        }
        return WebSocketConnection(task: task, first: hello)
    }

    /// The racer greets every client with `hello` at once, so its first message confirms
    /// the socket is open. A ping does not work here: its pong never completed while the
    /// unread hello was queued ahead of it (seen against the simulated racer).
    private func firstMessage(of task: URLSessionWebSocketTask) async throws -> URLSessionWebSocketTask.Message {
        try await withThrowingTaskGroup { group in
            group.addTask { try await task.receive() }
            group.addTask {
                try await Task.sleep(for: openTimeout)
                throw LinkError.openTimedOut
            }
            defer { group.cancelAll() }
            guard let message = try await group.next() else { throw LinkError.openTimedOut }
            return message
        }
    }
}

private final class WebSocketConnection: RacerConnection {
    let incoming: AsyncThrowingStream<SocketMessage, any Error>
    private let task: URLSessionWebSocketTask

    init(task: URLSessionWebSocketTask, first: URLSessionWebSocketTask.Message) {
        self.task = task
        incoming = AsyncThrowingStream { continuation in
            let reader = Task {
                do {
                    var next: URLSessionWebSocketTask.Message? = first
                    while true {
                        let message = if let pending = next { pending } else { try await task.receive() }
                        next = nil
                        switch message {
                        case let .data(data):
                            continuation.yield(.binary(data))
                        case let .string(text):
                            continuation.yield(.text(text))
                        @unknown default:
                            break
                        }
                    }
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in
                reader.cancel()
                task.cancel(with: .goingAway, reason: nil)
            }
        }
    }

    func send(_ message: SocketMessage) async throws {
        switch message {
        case let .text(text): try await task.send(.string(text))
        case let .binary(data): try await task.send(.data(data))
        }
    }

    func close() {
        task.cancel(with: .normalClosure, reason: nil)
    }
}
