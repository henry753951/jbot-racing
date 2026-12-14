import Foundation
import RacingLink
import RacingWire
import Testing

@MainActor
@Suite(.timeLimit(.minutes(1)))
struct RacerLinkTests {
    let transport = InMemoryTransport()
    let link: RacerLink

    init() {
        link = RacerLink(
            transport: transport,
            reconnectPolicy: ReconnectPolicy(initialDelay: .milliseconds(5), maxDelay: .milliseconds(20)),
        )
    }

    @Test func `keeps the racer's hello and newest state`() async throws {
        let racer = try await connectedRacer(link, transport)
        try await racer.sendHello(name: "jetbot")
        try await racer.sendState(maxDuty: 0.4, recording: "20261214-101500-lap")

        await waitUntil { link.latest != nil }
        #expect(link.hello?.name == "jetbot")
        #expect(link.hello?.commandTimeoutS == 0.3)
        #expect(link.latest?.maxDuty == 0.4)
        #expect(link.latest?.recording == "20261214-101500-lap")
        link.disconnect()
    }

    @Test func `forgets hello and state when the racer drops, then reconnects`() async throws {
        let first = try await connectedRacer(link, transport)
        try await first.sendHello()
        try await first.sendState()
        await waitUntil { link.latest != nil }

        await first.close()
        await waitUntil { link.state != .connected }
        #expect(link.hello == nil)
        #expect(link.latest == nil)
        #expect(link.lastError as? LinkError == .closedByRacer)

        var peers = transport.peers.makeAsyncIterator()
        let second = try #require(await peers.next())
        await waitUntil { link.state == .connected }
        try await second.sendHello(name: "again")
        await waitUntil { link.hello?.name == "again" }
        #expect(link.lastError == nil)
        link.disconnect()
    }

    @Test func `retries until the racer accepts`() async throws {
        transport.refuseConnections(3)
        try link.connect(to: #require(RacerAddress("racer.test")))

        await waitUntil {
            if case .waitingToRetry = link.state { link.lastError != nil } else { false }
        }
        await waitUntil { link.state == .connected }
        #expect(transport.connectAttempts == 4)
        link.disconnect()
        #expect(link.state == .disconnected)
    }

    @Test func `reconnects when the racer goes silent`() async throws {
        let link = RacerLink(
            transport: transport,
            reconnectPolicy: ReconnectPolicy(initialDelay: .milliseconds(5), maxDelay: .milliseconds(20)),
            silenceTimeout: .milliseconds(200),
        )
        _ = try await connectedRacer(link, transport)

        await waitUntil { link.lastError as? LinkError == .racerStoppedResponding }
        var peers = transport.peers.makeAsyncIterator()
        _ = try #require(await peers.next())
        await waitUntil { link.state == .connected }
        link.disconnect()
    }

    @Test func `asks for video while frames are consumed, also after a reconnect`() async throws {
        let frames = link.frames()
        let racer = try await connectedRacer(link, transport)
        #expect(try ClientText(#require(await racer.next())).fields["on"] as? Bool == true)

        let jpeg = Data([0xFF, 0xD8, 0xFF, 0xD9])
        var header = Data()
        withUnsafeBytes(of: UInt32(7).littleEndian) { header.append(contentsOf: $0) }
        withUnsafeBytes(of: 1.5.bitPattern.littleEndian) { header.append(contentsOf: $0) }
        await racer.sendBinary(header + jpeg)
        var iterator = frames.makeAsyncIterator()
        #expect(await iterator.next() == Frame(seq: 7, t: 1.5, jpeg: jpeg))

        await racer.close()
        var peers = transport.peers.makeAsyncIterator()
        let second = try #require(await peers.next())
        let resent = try ClientText(#require(await second.next()))
        #expect(resent.type == "video")
        #expect(resent.fields["on"] as? Bool == true)
        link.disconnect()
    }

    @Test func `stops video when the last consumer goes`() async throws {
        let racer = try await connectedRacer(link, transport)
        let first = Task { for await _ in link.frames() {} }
        let second = Task { for await _ in link.frames() {} }
        let on = try ClientText(#require(await racer.next()))
        #expect(on.type == "video" && on.fields["on"] as? Bool == true)

        first.cancel()
        second.cancel()
        let off = try ClientText(#require(await racer.next()))
        #expect(off.type == "video")
        #expect(off.fields["on"] as? Bool == false)
        link.disconnect()
    }

    @Test func `asks for overhead pictures while they are consumed, also after a reconnect`() async throws {
        let overhead = link.overheadFrames()
        let racer = try await connectedRacer(link, transport)
        let on = try ClientText(#require(await racer.next()))
        #expect(on.type == "overhead" && on.fields["on"] as? Bool == true)

        await racer.close()
        var peers = transport.peers.makeAsyncIterator()
        let second = try #require(await peers.next())
        let resent = try ClientText(#require(await second.next()))
        #expect(resent.type == "overhead" && resent.fields["on"] as? Bool == true)
        withExtendedLifetime(overhead) {}
        link.disconnect()
    }

    @Test func `stops overhead pictures when the last consumer goes`() async throws {
        let racer = try await connectedRacer(link, transport)
        let consumer = Task { for await _ in link.overheadFrames() {} }
        let on = try ClientText(#require(await racer.next()))
        #expect(on.type == "overhead" && on.fields["on"] as? Bool == true)

        consumer.cancel()
        let off = try ClientText(#require(await racer.next()))
        #expect(off.type == "overhead" && off.fields["on"] as? Bool == false)
        link.disconnect()
    }

    @Test func `hands overhead pictures and camera frames each to their own consumers`() async throws {
        let frames = link.frames()
        let overhead = link.overheadFrames()
        let racer = try await connectedRacer(link, transport)
        let camera = Frame(seq: 7, t: 1.5, jpeg: Data([0xFF, 0xD8, 0xFF, 0xD9]))
        let above = Frame(seq: 3, t: 1_797_248_000.25, jpeg: Data([0xFF, 0xD8, 0xAB]))

        await racer.sendBinary(above.encodedOverhead())
        await racer.sendBinary(camera.encoded())
        var frameIterator = frames.makeAsyncIterator()
        var overheadIterator = overhead.makeAsyncIterator()
        #expect(await frameIterator.next() == camera)
        #expect(await overheadIterator.next() == above)
        link.disconnect()
    }

    @Test func `sends an overhead picture as a tagged binary message once connected`() async throws {
        let picture = Frame(seq: 0, t: 1_797_248_000.25, jpeg: Data([0xFF, 0xD8, 0xFF, 0xD9]))
        #expect(!link.sendOverhead(picture))

        let racer = try await connectedRacer(link, transport)
        #expect(link.sendOverhead(picture))
        let data = try #require(await racer.nextBinary())
        #expect(try Frame(decodingOverhead: data) == picture)
        link.disconnect()
    }

    @Test func `surfaces refusals once while they repeat`() async throws {
        let racer = try await connectedRacer(link, transport)
        try await racer.sendError("unknown type 'imu'")
        await waitUntil { link.notice != nil }
        let first = try #require(link.notice)
        #expect(first.message == "unknown type 'imu'")

        try await racer.sendError("unknown type 'imu'")
        try await racer.sendError("unknown type 'imu'")
        await waitUntil { link.notice?.count == 3 }
        #expect(link.notice?.id == first.id)

        try await racer.sendError("the e-stop is engaged")
        await waitUntil { link.notice?.message == "the e-stop is engaged" }
        #expect(link.notice?.id != first.id)
        #expect(link.notice?.count == 1)
        link.disconnect()
    }

    @Test func `raises a notice for a message it cannot read`() async throws {
        let racer = try await connectedRacer(link, transport)
        await racer.sendText(#"{"type":"state","t":1}"#)
        await waitUntil { link.notice != nil }
        #expect(link.notice?.message.contains("state") == true)
        link.disconnect()
    }

    @Test func `e-stop stops the wheels first and blocks drives until released`() async throws {
        let racer = try await connectedRacer(link, transport)
        #expect(link.engageEstop())
        #expect(link.isEstopped)
        #expect(!link.send(.drive(Drive(left: 0.5, right: 0.5))))

        let stop = try ClientText(#require(await racer.next()))
        #expect(stop.type == "drive")
        #expect(stop.fields["left"] as? Double == 0)
        let estop = try ClientText(#require(await racer.next()))
        #expect(estop.type == "estop")
        #expect(estop.fields["engaged"] as? Bool == true)

        try await racer.sendState(estopped: true)
        await waitUntil { link.latest?.estopped == true }
        #expect(link.releaseEstop())
        #expect(!link.isEstopped)
        #expect(link.send(.drive(Drive(left: 0.1, right: 0.1))))
        let release = try ClientText(#require(await racer.next()))
        #expect(release.type == "estop")
        #expect(release.fields["engaged"] as? Bool == false)
        link.disconnect()
    }

    @Test func `follows an e-stop engaged by someone else`() async throws {
        let racer = try await connectedRacer(link, transport)
        try await racer.sendState(estopped: true)
        await waitUntil { link.isEstopped }
        #expect(!link.send(.drive(Drive(left: 0.2, right: 0.2))))
        link.disconnect()
    }

    @Test func `sends nothing while not connected`() {
        #expect(!link.send(.drive(.stop)))
        #expect(!link.engageEstop())
    }

    @Test func `replaces the presets on every hello`() async throws {
        let first = try await connectedRacer(link, transport)
        try await first.sendHello()
        try await first.sendPreset("follow")
        try await first.sendPreset("course", mode: "course")
        await waitUntil { link.presets.count == 2 }
        #expect(link.presets.map(\.name) == ["follow", "course"])
        #expect(link.presets.last?.mode == "course")

        await first.close()
        var peers = transport.peers.makeAsyncIterator()
        let second = try #require(await peers.next())
        await waitUntil { link.state == .connected }
        try await second.sendHello(name: "again")
        try await second.sendPreset("fast")
        await waitUntil { link.presets.map(\.name) == ["fast"] }
        link.disconnect()
    }

    @Test func `keeps the newest run status, also after the racer drops`() async throws {
        let racer = try await connectedRacer(link, transport)
        try await racer.sendRunStatus(phase: "placing")
        await waitUntil { link.run?.phase == .placing }
        #expect(link.run?.startLine == true)
        try await racer.sendRunStatus(phase: "finished", lap: 2)
        await waitUntil { link.run?.phase == .finished }
        #expect(link.run?.lap == 2)

        await racer.close()
        await waitUntil { link.state != .connected }
        #expect(link.run?.phase == .finished)
        link.disconnect()
    }

    @Test func `collects the lap times of the current run`() async throws {
        let racer = try await connectedRacer(link, transport)
        try await racer.sendRunStatus(phase: "running", lap: 0)
        try await racer.sendRunStatus(phase: "running", lap: 1, lastLapS: 20.5)
        try await racer.sendRunStatus(phase: "running", lap: 1, lastLapS: 20.5)
        try await racer.sendRunStatus(phase: "finished", lap: 2, lastLapS: 19.25)
        await waitUntil { link.run?.phase == .finished }
        #expect(link.lapTimes == [20.5, 19.25])

        try await racer.sendRunStatus(run: "r2", phase: "starting")
        await waitUntil { link.run?.run == "r2" }
        #expect(link.lapTimes.isEmpty)
        link.disconnect()
    }

    @Test func `keeps the newest map pose and a bounded trail of its run`() async throws {
        let racer = try await connectedRacer(link, transport)
        try await racer.sendRunStatus(phase: "running")
        let count = RacerLink.mapTrailLength + 5
        for index in 0 ..< count {
            try await racer.sendMapPose(s: Double(index))
        }
        await waitUntil { link.mapPose?.s == Double(count - 1) }
        #expect(link.mapTrail.count == RacerLink.mapTrailLength)
        #expect(link.mapTrail.first?.s == 5)
        #expect(link.mapTrail.last == link.mapPose)

        await racer.close()
        await waitUntil { link.state != .connected }
        #expect(link.mapPose?.s == Double(count - 1))
        link.disconnect()
    }

    @Test func `starts a new trail when the run changes`() async throws {
        let racer = try await connectedRacer(link, transport)
        try await racer.sendRunStatus(phase: "running")
        try await racer.sendMapPose(s: 1)
        try await racer.sendMapPose(s: 2)
        await waitUntil { link.mapTrail.count == 2 }

        try await racer.sendMapPose(run: "r2", s: 0.5)
        await waitUntil { link.mapPose?.run == "r2" }
        #expect(link.mapTrail.map(\.s) == [0.5])

        try await racer.sendRunStatus(run: "r3", phase: "starting")
        await waitUntil { link.run?.run == "r3" }
        #expect(link.mapPose == nil)
        #expect(link.mapTrail.isEmpty)
        link.disconnect()
    }

    @Test func `keeps the newest pilot view of the current run`() async throws {
        let racer = try await connectedRacer(link, transport)
        try await racer.sendRunStatus(phase: "running")
        try await racer.sendPilotView(curvature: 0.1)
        try await racer.sendPilotView(curvature: -0.3)
        await waitUntil { link.pilotView?.curvature == -0.3 }
        #expect(link.pilotView?.cells == [.road, .road, .edge, .edge])

        try await racer.sendRunStatus(phase: "stopped")
        await waitUntil { link.run?.phase == .stopped }
        #expect(link.pilotView?.curvature == -0.3)

        try await racer.sendRunStatus(run: "r2", phase: "starting")
        await waitUntil { link.run?.run == "r2" }
        #expect(link.pilotView == nil)
        link.disconnect()
    }

    @Test func `keeps the newest wheel calibration across connections`() async throws {
        let first = try await connectedRacer(link, transport)
        try await first.sendWheelCalibration(forward: 2.5)
        await waitUntil { link.wheelCalibration != nil }
        #expect(link.wheelCalibration?.leftDeadband == 0.11)
        #expect(link.wheelCalibration?.turn == 6.25)

        await first.close()
        await waitUntil { link.state != .connected }
        #expect(link.wheelCalibration?.forward == 2.5)

        var peers = transport.peers.makeAsyncIterator()
        let second = try #require(await peers.next())
        await waitUntil { link.state == .connected }
        try await second.sendHello()
        try await second.sendWheelCalibration(run: "r2", forward: 3)
        await waitUntil { link.wheelCalibration?.run == "r2" }
        #expect(link.wheelCalibration?.forward == 3)
        link.disconnect()
    }

    @Test func `starts and stops a run`() async throws {
        let racer = try await connectedRacer(link, transport)
        #expect(link.send(.startRun(StartRun(preset: "follow", laps: 3, record: false))))
        #expect(link.send(.stopRun))
        let start = try ClientText(#require(await racer.next()))
        #expect(start.type == "start_run")
        #expect(start.fields["preset"] as? String == "follow")
        #expect(start.fields["laps"] as? Int == 3)
        #expect(start.fields["record"] as? Bool == false)
        let stop = try ClientText(#require(await racer.next()))
        #expect(stop.type == "stop_run")
        #expect(stop.fields.isEmpty)
        link.disconnect()
    }

    @Test func `streams sensor samples`() async throws {
        let racer = try await connectedRacer(link, transport)
        let imu = Imu(t: 1, gyro: SIMD3(0, 0, 0.5), accel: .zero, gravity: SIMD3(0, 0, -9.8))
        #expect(link.send(.imu(imu)))
        let sent = try ClientText(#require(await racer.next()))
        #expect(sent.type == "imu")
        #expect(sent.fields["gyro_z"] as? Double == 0.5)
        link.disconnect()
    }
}
