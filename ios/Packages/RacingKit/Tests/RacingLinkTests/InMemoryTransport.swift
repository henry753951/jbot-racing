import Foundation
import RacingLink
import Synchronization
import Testing

/// Connects the link to in-process racer peers instead of a socket.
final class InMemoryTransport: RacerTransport {
    /// The racer side of every accepted connection, in order.
    let peers: AsyncStream<RacerPeer>
    private let acceptor: AsyncStream<RacerPeer>.Continuation
    private let refusals = Mutex(0)
    private let attempts = Mutex(0)

    init() {
        (peers, acceptor) = AsyncStream.makeStream(of: RacerPeer.self)
    }

    var connectAttempts: Int {
        attempts.withLock { $0 }
    }

    func refuseConnections(_ count: Int) {
        refusals.withLock { $0 = count }
    }

    func connect(to _: RacerAddress) async throws -> any RacerConnection {
        attempts.withLock { $0 += 1 }
        let refused = refusals.withLock { remaining in
            guard remaining > 0 else { return false }
            remaining -= 1
            return true
        }
        if refused {
            throw URLError(.cannotConnectToHost)
        }
        let (toRacer, toRacerContinuation) = AsyncThrowingStream.makeStream(of: SocketMessage.self)
        let (toClient, toClientContinuation) = AsyncThrowingStream.makeStream(of: SocketMessage.self)
        acceptor.yield(RacerPeer(incoming: toRacer, outgoing: toClientContinuation))
        return InMemoryConnection(incoming: toClient, outgoing: toRacerContinuation)
    }
}

private struct InMemoryConnection: RacerConnection {
    let incoming: AsyncThrowingStream<SocketMessage, any Error>
    let outgoing: AsyncThrowingStream<SocketMessage, any Error>.Continuation

    func send(_ message: SocketMessage) async throws {
        outgoing.yield(message)
    }

    func close() {
        outgoing.finish()
    }
}

/// Plays the racer on one connection.
actor RacerPeer {
    private var incoming: AsyncThrowingStream<SocketMessage, any Error>.AsyncIterator
    private let outgoing: AsyncThrowingStream<SocketMessage, any Error>.Continuation

    init(
        incoming: AsyncThrowingStream<SocketMessage, any Error>,
        outgoing: AsyncThrowingStream<SocketMessage, any Error>.Continuation,
    ) {
        self.incoming = incoming.makeAsyncIterator()
        self.outgoing = outgoing
    }

    /// The next text message from the client, passing over binary ones, or nil once it
    /// closed the connection.
    func next() async throws -> String? {
        while let message = try await nextMessage() {
            if case let .text(text) = message { return text }
        }
        return nil
    }

    /// The next binary message from the client, passing over text ones, or nil once it
    /// closed the connection.
    func nextBinary() async throws -> Data? {
        while let message = try await nextMessage() {
            if case let .binary(data) = message { return data }
        }
        return nil
    }

    private func nextMessage() async throws -> SocketMessage? {
        var iterator = incoming
        defer { incoming = iterator }
        return try await iterator.next(isolation: self)
    }

    /// The next message from the client whose type is not one of `skipping`.
    func next(skipping types: Set<String>) async throws -> String? {
        while let text = try await next() {
            if try !types.contains(ClientText(text).type) { return text }
        }
        return nil
    }

    func send(json object: [String: any Sendable]) throws {
        let data = try JSONSerialization.data(withJSONObject: object)
        outgoing.yield(.text(String(decoding: data, as: UTF8.self)))
    }

    func sendText(_ text: String) {
        outgoing.yield(.text(text))
    }

    func sendHello(name: String = "jetbot") throws {
        try send(json: [
            "type": "hello", "name": name, "camera_width": 640, "camera_height": 480, "camera_fps": 30,
            "command_timeout_s": 0.3,
        ])
    }

    func sendState(estopped: Bool = false, maxDuty: Double = 0.3, recording: String? = nil) throws {
        try send(json: [
            "type": "state", "t": 1_765_000_000.25, "left": 0.2, "right": -0.1, "estopped": estopped,
            "max_duty": maxDuty, "recording": recording.map { $0 as any Sendable } ?? NSNull(), "recorded_frames": 0,
            "camera_fps": 29.5,
        ])
    }

    func sendPreset(_ name: String, mode: String = "follow") throws {
        try send(json: ["type": "run_preset", "name": name, "mode": mode, "description": "\(name) preset"])
    }

    func sendRunStatus(run: String = "r1", phase: String, lap: Int = 0, lastLapS: Double = 0) throws {
        try send(json: [
            "type": "run_status", "run": run, "preset": "follow", "phase": phase, "message": "", "laps": 2,
            "lap": lap, "losses": 0, "elapsed_s": 0, "last_lap_s": lastLapS, "best_lap_s": 0, "start_line": true,
            "curvature": 0.1, "quality": 0.8,
        ])
    }

    func sendMapPose(run: String = "r1", s: Double, fit: Double = 1.8) throws {
        try send(json: ["type": "map_pose", "run": run, "x": 400, "y": 250, "heading": 0.5, "s": s, "fit": fit])
    }

    func sendPilotView(run: String = "r1", curvature: Double = 0.4) throws {
        try send(json: [
            "type": "pilot_view", "run": run, "curvature": curvature, "quality": 1.7, "dash": 0.8,
            "start_line": false, "left": 0.18, "right": 0.12, "look": 1.5,
            "scores": Array(repeating: "0.5", count: 61).joined(separator: ","), "cells": "..gg", "cells_wide": 2,
            "cells_deep": 2, "x_min": -1, "x_max": 1, "z_min": 0.2, "z_max": 1.8,
        ])
    }

    func sendWheelCalibration(run: String = "r1", forward: Double = 2.5) throws {
        try send(json: [
            "type": "wheel_calibration", "run": run, "left_deadband": 0.11, "right_deadband": 0.13,
            "forward": forward, "turn": 6.25, "t": 1_765_700_000.5,
        ])
    }

    func sendError(_ message: String) throws {
        try send(json: ["type": "error", "message": message])
    }

    func sendBinary(_ data: Data) {
        outgoing.yield(.binary(data))
    }

    func close() {
        outgoing.finish()
    }
}

/// A client message as the racer would read it: its type and raw fields.
struct ClientText {
    let type: String
    let fields: [String: Any]

    init(_ text: String) throws {
        var object = try #require(try JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any])
        type = try #require(object.removeValue(forKey: "type") as? String)
        fields = object
    }
}
