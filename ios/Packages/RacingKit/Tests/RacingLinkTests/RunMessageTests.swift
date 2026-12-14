import RacingLink
import RacingWire
import Testing

private func status(_ phase: RunPhase, _ message: String, lap: Int = 0, laps: Int = 2) -> RunStatus {
    RunStatus(
        run: "r1", preset: "follow-h15", phase: phase, message: message, laps: laps, lap: lap, losses: 0,
        elapsedS: 0, lastLapS: 0, bestLapS: 0, startLine: false, curvature: 0, quality: 0,
    )
}

struct RunMessageTests {
    @Test func `replaces the pilot's messages it recognises with the app's own`() {
        #expect(status(.starting, "starting the pilot").displayMessage == "Starting the pilot…")
        #expect(
            status(.placing, "Place the robot just behind the start line, facing along the track").displayMessage
                == "Place the robot just behind the start line, facing along the track.",
        )
        #expect(status(.countdown, "Starting in 3").displayMessage == "Countdown 3")
        #expect(status(.running, "follow-h15: lap 2 of 2", lap: 1).displayMessage == "Lap 2 of 2")
        #expect(
            status(.running, "follow-adaptive: lap 1 of 2, speed x0.92").displayMessage
                == "Lap 1 of 2 · speed ×0.92",
        )
        #expect(status(.finished, "2 laps in 40.12 s, best 19.5 s").displayMessage == "2 laps in 40.1 s, best 19.5 s")
        #expect(
            status(.failed, "time limit reached: no lap completed").displayMessage
                == "Time limit reached: No lap completed.",
        )
        #expect(status(.stopped, "e-stop").displayMessage == "Stopped by the emergency stop.")
    }

    @Test func `passes any other message on as sent`() {
        #expect(status(.running, "measuring the left wheel").displayMessage == "measuring the left wheel")
        #expect(status(.countdown, "soon").displayMessage == "soon")
        #expect(status(.failed, "motors: I2C error").displayMessage == "motors: I2C error")
        #expect(status(.finished, "").displayMessage == "")
    }
}
