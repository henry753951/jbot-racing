import Foundation
import RacingWire

public extension RunStatus {
    /// `message` in the app's language. The racer and its pilot write English; a message
    /// whose meaning the app can tell from the phase and the run's own fields becomes the
    /// app's text, and any other is returned as sent.
    var displayMessage: String {
        switch phase {
        case .starting:
            return String(localized: "Starting the pilot…")
        case .placing:
            return String(localized: "Place the robot just behind the start line, facing along the track.")
        case .countdown:
            if let match = message.wholeMatch(of: /Starting in (\d+)/), let seconds = Int(match.1) {
                return String(localized: "Countdown \(seconds)")
            }
        case .running:
            if let match = message.wholeMatch(of: /.+: lap \d+ of \d+(?:, speed x(\d+\.\d+))?/) {
                let lapText = String(localized: "Lap \(min(lap + 1, laps)) of \(laps)")
                guard let factor = match.1.flatMap({ Double($0) }) else { return lapText }
                let speed = factor.formatted(.number.precision(.fractionLength(2)))
                return String(localized: "\(lapText) · speed ×\(speed)")
            }
        case .finished:
            if let summary = Self.lapSummary(message) { return summary }
        case .failed:
            if let match = message.wholeMatch(of: /time limit reached: (.+)/),
               let summary = Self.lapSummary(String(match.1))
            {
                return String(localized: "Time limit reached: \(summary)")
            }
            if let match = message
                .wholeMatch(of: /the start line was not in view for (\d+) s; place the robot just behind it/),
               let seconds = Int(match.1)
            {
                return String(
                    localized: "The start line was not in view for \(seconds) s. Place the robot just behind it.",
                )
            }
        case .stopped:
            switch message {
            case "stopped on request": return String(localized: "Stopped on request.")
            case "e-stop": return String(localized: "Stopped by the emergency stop.")
            case "the phone that started the run disconnected":
                return String(localized: "The phone that started the run disconnected.")
            default: break
            }
        }
        return message
    }

    /// The pilot's lap summary, "N laps in T s, best B s" or "no lap completed".
    private static func lapSummary(_ text: String) -> String? {
        if text == "no lap completed" { return String(localized: "No lap completed.") }
        guard let match = text.wholeMatch(of: /(\d+) laps in ([\d.]+) s, best ([\d.]+) s/),
              let count = Int(match.1), let total = Double(match.2), let best = Double(match.3)
        else { return nil }
        let format = FloatingPointFormatStyle<Double>.number.precision(.fractionLength(1))
        return String(
            localized: "\(count) laps in \(total.formatted(format)) s, best \(best.formatted(format)) s",
        )
    }
}
