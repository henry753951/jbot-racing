import Foundation
import Observation
import os
import RacingWire

public enum LinkState: Equatable, Sendable {
    case disconnected
    case connecting
    case connected
    /// The last attempt failed or the connection dropped; the next attempt starts after `delay`.
    case waitingToRetry(failures: Int, delay: Duration)
}

/// Something the racer refused or sent that could not be read, for the user. The same
/// message arriving again within the link's repeat window keeps its `id` and only raises
/// `count`, so a stream the racer refuses many times a second surfaces once.
public struct Notice: Equatable, Sendable, Identifiable {
    public let id: Int
    public let message: String
    /// How often the message arrived since this notice was raised.
    public let count: Int
}

/// The phone's connection to the racer. Keeps the racer's hello, newest state, run presets,
/// newest run status, where the run's pilot places the robot on the map and what it sees, and
/// the newest wheel calibration; hands camera frames to consumers (asking for video only while
/// there are any), surfaces the racer's refusals as `notice`, and reconnects with backoff
/// until `disconnect()`.
///
/// The racer is the authority on driving: it stops the motors when drives stop arriving
/// or this connection closes. The link only avoids sending drives it knows the racer
/// would refuse.
@MainActor
@Observable
public final class RacerLink {
    public private(set) var state: LinkState = .disconnected
    public private(set) var address: RacerAddress?
    /// Why the last attempt failed or the last connection dropped; cleared once connected.
    public private(set) var lastError: (any Error)?
    /// The racer's hello on this connection; nil while not connected.
    public private(set) var hello: Hello?
    /// The racer's newest state; nil until the first one and while not connected.
    public private(set) var latest: StateMessage?
    /// Whether the e-stop is latched as far as this phone knows: the last e-stop it sent
    /// until a state confirms it, the racer's state otherwise. Changes only when it flips,
    /// so views can read it without following every state.
    public private(set) var isEstopped = false
    /// The racer's run presets, in the order it sent them; replaced on every new connection.
    public private(set) var presets: [RunPreset] = []
    /// The racer's newest run status, kept after the connection drops so the last run's
    /// result stays readable; nil until the racer reports a run.
    public private(set) var run: RunStatus?
    /// Seconds per lap of `run`, in order, as this phone saw each lap complete; a lap that
    /// completed while it was not connected is missing.
    public private(set) var lapTimes: [Double] = []
    /// The pilot's newest place for the robot on the poster map, kept like `run`; nil until
    /// one arrives and once a run status names another run.
    public private(set) var mapPose: MapPose?
    /// The newest map poses of `mapPose`'s run, oldest first: at most `mapTrailLength`,
    /// about the last 15 s at the pilot's rate. Changes with every pose, so read it only in
    /// the view that draws it.
    public private(set) var mapTrail: [MapPose] = []
    /// What the pilot of the current run sees, kept like `mapPose`: nil until one arrives and
    /// once a run status names another run. Changes about 5 times a second, so read it only
    /// in the view that draws it.
    public private(set) var pilotView: PilotView?
    /// The newest wheel calibration the racer reported, on any connection; nil until one
    /// arrives.
    public private(set) var wheelCalibration: WheelCalibration?
    public private(set) var notice: Notice?

    @ObservationIgnored private let transport: any RacerTransport
    @ObservationIgnored private let reconnectPolicy: ReconnectPolicy
    @ObservationIgnored private let silenceTimeout: Duration
    @ObservationIgnored private let noticeRepeatWindow: Duration
    @ObservationIgnored private let logger = Logger(subsystem: "RacingLink", category: "RacerLink")
    @ObservationIgnored private var runTask: Task<Void, Never>?
    @ObservationIgnored private var commandOutbox: AsyncStream<String>.Continuation?
    /// IMU, pose and marker samples: only the newest matter, so a stalled socket drops
    /// old ones instead of queueing commands behind them.
    @ObservationIgnored private var sensorOutbox: AsyncStream<String>.Continuation?
    @ObservationIgnored private var frameConsumers: [UUID: AsyncStream<Frame>.Continuation] = [:]
    @ObservationIgnored private var estopRequest: Bool?
    @ObservationIgnored private var lastReceived = ContinuousClock.now
    @ObservationIgnored private var noticeRaisedAt = ContinuousClock.now

    private nonisolated static let sensorBacklog = 64
    public nonisolated static let mapTrailLength = 150

    /// The racer sends state at 10 Hz, so `silenceTimeout` without any message means it is
    /// gone even if the socket is still open (Wi-Fi lost, robot off), which TCP notices
    /// minutes later.
    public init(
        transport: any RacerTransport = WebSocketTransport(),
        reconnectPolicy: ReconnectPolicy = ReconnectPolicy(),
        silenceTimeout: Duration = .seconds(2),
        noticeRepeatWindow: Duration = .seconds(10),
    ) {
        self.transport = transport
        self.reconnectPolicy = reconnectPolicy
        self.silenceTimeout = silenceTimeout
        self.noticeRepeatWindow = noticeRepeatWindow
    }

    /// Connects to `address`, replacing any current connection, and reconnects with
    /// backoff whenever the connection fails.
    public func connect(to address: RacerAddress) {
        let previous = runTask
        previous?.cancel()
        self.address = address
        state = .connecting
        runTask = Task {
            await previous?.value
            await run(address)
        }
    }

    public func disconnect() {
        runTask?.cancel()
        runTask = nil
        state = .disconnected
    }

    /// Sends `message` if connected. Returns false without sending while not connected,
    /// for a drive while the e-stop is latched (`isEstopped`), which the racer would
    /// refuse, and for a message that cannot be encoded, which raises a notice.
    @discardableResult
    public func send(_ message: ClientMessage) -> Bool {
        switch message {
        case .drive, .manualDrive: if isEstopped { return false }
        default: break
        }
        guard let commandOutbox, let sensorOutbox else { return false }
        let text: String
        do {
            text = try message.encoded()
        } catch {
            raise(String(localized: "Not sent: \(error.reason)"))
            return false
        }
        switch message {
        case .imu, .pose, .marker:
            sensorOutbox.yield(text)
        case let .estop(estop):
            estopRequest = estop.engaged
            updateEstopped()
            commandOutbox.yield(text)
        case .drive, .manualDrive, .setMaxDuty, .setManualRise, .record, .video, .startRun, .stopRun:
            commandOutbox.yield(text)
        }
        return true
    }

    /// Stops the wheels, then latches the e-stop. Returns false when not connected.
    @discardableResult
    public func engageEstop() -> Bool {
        send(.drive(.stop))
        return send(.estop(Estop(engaged: true)))
    }

    @discardableResult
    public func releaseEstop() -> Bool {
        send(.estop(Estop(engaged: false)))
    }

    /// The newest camera frame each time the consumer asks for one. Video is on for this
    /// connection while anyone consumes frames, and asked for again after a reconnect.
    public func frames() -> AsyncStream<Frame> {
        let (stream, continuation) = AsyncStream.makeStream(of: Frame.self, bufferingPolicy: .bufferingNewest(1))
        let id = UUID()
        frameConsumers[id] = continuation
        if frameConsumers.count == 1 {
            send(.video(Video(on: true)))
        }
        continuation.onTermination = { [weak self] _ in
            Task { @MainActor in self?.removeFrameConsumer(id) }
        }
        return stream
    }

    private func removeFrameConsumer(_ id: UUID) {
        guard frameConsumers.removeValue(forKey: id) != nil, frameConsumers.isEmpty else { return }
        send(.video(Video(on: false)))
    }

    private func run(_ address: RacerAddress) async {
        var failures = 0
        while !Task.isCancelled {
            state = .connecting
            do {
                let connection = try await transport.connect(to: address)
                guard !Task.isCancelled else {
                    connection.close()
                    return
                }
                failures = 0
                try await runSession(on: connection)
            } catch {
                guard !Task.isCancelled else { return }
                lastError = error
                logger.notice("Connection to \(address) ended: \(error.localizedDescription)")
            }
            guard !Task.isCancelled else { return }
            failures += 1
            let delay = reconnectPolicy.delay(afterFailures: failures)
            state = .waitingToRetry(failures: failures, delay: delay)
            do {
                try await Task.sleep(for: delay)
            } catch {
                return
            }
        }
    }

    private func runSession(on connection: any RacerConnection) async throws {
        let (commands, commandOutbox) = AsyncStream.makeStream(of: String.self)
        let (sensors, sensorOutbox) = AsyncStream.makeStream(
            of: String.self,
            bufferingPolicy: .bufferingNewest(Self.sensorBacklog),
        )
        self.commandOutbox = commandOutbox
        self.sensorOutbox = sensorOutbox
        lastReceived = .now
        defer {
            self.commandOutbox = nil
            self.sensorOutbox = nil
            commandOutbox.finish()
            sensorOutbox.finish()
            connection.close()
            hello = nil
            latest = nil
            estopRequest = nil
            updateEstopped()
        }
        state = .connected
        lastError = nil
        if !frameConsumers.isEmpty {
            send(.video(Video(on: true)))
        }

        try await withThrowingTaskGroup { group in
            group.addTask {
                for await text in commands {
                    try await connection.send(text)
                }
            }
            group.addTask {
                for await text in sensors {
                    try await connection.send(text)
                }
            }
            group.addTask {
                for try await message in connection.incoming {
                    await self.handle(message)
                }
                throw LinkError.closedByRacer
            }
            group.addTask { try await self.watchForSilence() }
            defer { group.cancelAll() }
            try await group.next()
        }
    }

    private func watchForSilence() async throws {
        while true {
            try await Task.sleep(for: silenceTimeout / 4)
            if ContinuousClock.now - lastReceived > silenceTimeout {
                throw LinkError.racerStoppedResponding
            }
        }
    }

    private func handle(_ message: SocketMessage) {
        lastReceived = .now
        do {
            switch message {
            case let .binary(data):
                let frame = try Frame(decoding: data)
                for consumer in frameConsumers.values {
                    consumer.yield(frame)
                }
            case let .text(text):
                switch try RacerMessage(decoding: text) {
                case let .hello(hello):
                    self.hello = hello
                    presets = []
                case let .state(state):
                    if estopRequest == state.estopped {
                        estopRequest = nil
                    }
                    latest = state
                    updateEstopped()
                case let .runPreset(preset):
                    presets.append(preset)
                case let .runStatus(status):
                    var lapsSeen = run?.lap ?? 0
                    if status.run != run?.run {
                        lapTimes = []
                        lapsSeen = 0
                    }
                    if status.lap > lapsSeen, status.lastLapS > 0 {
                        lapTimes.append(status.lastLapS)
                    }
                    run = status
                    if let mapPose, mapPose.run != status.run {
                        self.mapPose = nil
                        mapTrail = []
                    }
                    if let pilotView, pilotView.run != status.run {
                        self.pilotView = nil
                    }
                case let .mapPose(pose):
                    if pose.run != mapPose?.run {
                        mapTrail = []
                    }
                    mapTrail.append(pose)
                    if mapTrail.count > Self.mapTrailLength {
                        mapTrail.removeFirst(mapTrail.count - Self.mapTrailLength)
                    }
                    mapPose = pose
                case let .pilotView(view):
                    pilotView = view
                case let .wheelCalibration(calibration):
                    wheelCalibration = calibration
                case let .error(error):
                    raise(error.message)
                }
            }
        } catch {
            raise(String(localized: "The racer sent a message this app can’t read: \(error.reason)"))
        }
    }

    private func updateEstopped() {
        let estopped = estopRequest ?? latest?.estopped ?? false
        if estopped != isEstopped {
            isEstopped = estopped
        }
    }

    private func raise(_ message: String) {
        let now = ContinuousClock.now
        if let notice, notice.message == message, now - noticeRaisedAt < noticeRepeatWindow {
            self.notice = Notice(id: notice.id, message: message, count: notice.count + 1)
            return
        }
        logger.notice("Notice: \(message)")
        noticeRaisedAt = now
        notice = Notice(id: (notice?.id ?? 0) + 1, message: message, count: 1)
    }
}
