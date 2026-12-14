import RacingLink
import RacingWire
import Testing

struct StickMixTests {
    @Test func `full throttle drives both wheels at the scale`() {
        #expect(Drive(throttle: 1, turn: 0, scale: 0.4) == Drive(left: 0.4, right: 0.4))
        #expect(Drive(throttle: -1, turn: 0, scale: 1) == Drive(left: -1, right: -1))
    }

    @Test func `turning right speeds up the left wheel`() {
        let drive = Drive(throttle: 0, turn: 1, scale: 1)
        #expect(drive == Drive(left: 1, right: -1))
    }

    @Test func `a small turn steers much less than in proportion`() {
        #expect(Drive(throttle: 0, turn: 0.5, scale: 1) == Drive(left: 0.25, right: -0.25))
        #expect(Drive(throttle: 0, turn: -0.5, scale: 1) == Drive(left: -0.25, right: 0.25))
    }

    @Test func `the turn weight softens steering against the throttle`() {
        let drive = Drive(throttle: 0.5, turn: 1, scale: 1, turnWeight: 0.4)
        #expect(abs(drive.left - 0.9) < 1e-12)
        #expect(abs(drive.right - 0.1) < 1e-12)
    }

    @Test func `a turn at full throttle is kept by normalising`() {
        let drive = Drive(throttle: 1, turn: 0.5, scale: 1)
        #expect(drive.left == 1)
        #expect(abs(drive.right - 0.6) < 1e-12)
    }

    @Test func `inputs and scale are clamped`() {
        #expect(Drive(throttle: 3, turn: 0, scale: 2) == Drive(left: 1, right: 1))
        #expect(Drive(throttle: 1, turn: 0, scale: -1) == Drive(left: 0, right: 0))
    }

    @Test func `the throttle expo slows light pushes but keeps full throttle`() {
        let half = Drive(throttle: 0.5, turn: 0, scale: 1, throttleExpo: 0.6)
        #expect(abs(half.left - 0.275) < 1e-12)
        #expect(half.left == half.right)
        #expect(Drive(throttle: 1, turn: 0, scale: 1, throttleExpo: 0.6) == Drive(left: 1, right: 1))
        let reverse = Drive(throttle: -0.5, turn: 0, scale: 1, throttleExpo: 0.6)
        #expect(abs(reverse.left + 0.275) < 1e-12)
    }

    @Test func `the throttle curve is linear without expo and cubic at full expo`() {
        #expect(Drive.throttleCurve(0.3, expo: 0) == 0.3)
        #expect(abs(Drive.throttleCurve(0.5, expo: 1) - 0.125) < 1e-12)
        #expect(Drive.throttleCurve(2, expo: 5) == 1)
        #expect(Drive.throttleCurve(-1, expo: 0.6) == -1)
    }

    @Test func `a centred stick stops`() {
        #expect(Drive(throttle: 0, turn: 0, scale: 0.7) == .stop)
    }
}

@MainActor
@Suite(.timeLimit(.minutes(1)))
struct DriveSenderTests {
    let clock = ManualClock()

    @Test func `repeats the held drive every interval and ends with one stop`() async {
        var sent: [Drive] = []
        let sender = DriveSender(interval: .milliseconds(50), clock: clock) { sent.append($0) }
        var sleeps = clock.sleeps.makeAsyncIterator()
        let forward = Drive(left: 0.3, right: 0.3)

        sender.hold(forward)
        await sleeps.next()
        #expect(sent == [forward])

        clock.advance(by: .milliseconds(49))
        await Task.yield()
        #expect(sent == [forward])
        clock.advance(by: .milliseconds(1))
        await sleeps.next()
        #expect(sent == [forward, forward])

        let left = Drive(left: -0.1, right: 0.3)
        sender.hold(left)
        #expect(sent == [forward, forward])
        clock.advance(by: .milliseconds(50))
        await sleeps.next()
        #expect(sent == [forward, forward, left])

        sender.release()
        #expect(sent == [forward, forward, left, .stop])
        clock.advance(by: .seconds(1))
        await Task.yield()
        #expect(sent == [forward, forward, left, .stop])
        #expect(!sender.isSending)
    }

    @Test func `release without a hold sends nothing`() {
        var sent: [Drive] = []
        let sender = DriveSender(clock: clock) { sent.append($0) }
        sender.release()
        #expect(sent.isEmpty)
    }

    @Test func `holding again after a release starts a new run`() async {
        var sent: [Drive] = []
        let sender = DriveSender(interval: .milliseconds(50), clock: clock) { sent.append($0) }
        var sleeps = clock.sleeps.makeAsyncIterator()
        let back = Drive(left: -0.2, right: -0.2)

        sender.hold(back)
        await sleeps.next()
        sender.release()
        sender.hold(back)
        await sleeps.next()
        #expect(sent == [back, .stop, back])
        sender.release()
    }
}

struct RacerAddressTests {
    @Test func `reads a host with or without a port`() throws {
        let plain = try #require(RacerAddress("jetbot.local"))
        #expect(plain.port == 8770)
        #expect(plain.url.absoluteString == "ws://jetbot.local:8770/ws")
        let withPort = try #require(RacerAddress(" 192.168.0.162:9000 "))
        #expect(withPort.host == "192.168.0.162")
        #expect(withPort.port == 9000)
        #expect(withPort.description == "192.168.0.162:9000")
    }

    @Test func `reads IPv6 addresses`() throws {
        #expect(try #require(RacerAddress("[::1]:8771")).url.absoluteString == "ws://[::1]:8771/ws")
        #expect(try #require(RacerAddress("fe80::1")).port == 8770)
        #expect(try #require(RacerAddress("[::1]")).description == "[::1]:8770")
    }

    @Test(arguments: ["", "  ", "host:", "host:0", "host:70000", "host:port", "two words", "[::1]x"])
    func `refuses what is not an address`(text: String) {
        #expect(RacerAddress(text) == nil)
    }
}
