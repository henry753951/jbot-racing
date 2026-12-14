import Foundation
import RacingDesign
import RacingLink
import RacingWire
import SwiftUI

/// Runs the racer's wheel calibration (its preset with mode "calibrate"), follows it, stops
/// it, and shows the newest result the racer reported.
struct WheelCalibrationSection: View {
    let link: RacerLink
    @State private var startTaps = 0

    var body: some View {
        Section {
            if let run = calibrationRun, !run.phase.isFinal {
                HStack(spacing: Spacing.medium) {
                    ProgressView()
                    Text(run.displayMessage.isEmpty ? String(localized: "Calibrating…") : run.displayMessage)
                }
                .accessibilityElement(children: .combine)
                Button(role: .destructive) {
                    link.send(.stopRun)
                } label: {
                    Label("Stop Calibration", systemImage: "stop.fill")
                }
                .tint(.red)
                .disabled(link.state != .connected)
            } else {
                Button {
                    guard let preset = calibratePreset else { return }
                    startTaps += 1
                    link.send(.startRun(StartRun(preset: preset.name, laps: 1, record: false)))
                } label: {
                    Label("Start Calibration", systemImage: "gauge.with.dots.needle.33percent")
                }
                .disabled(blocker != nil)
                if let run = calibrationRun, run.phase != .finished, !run.displayMessage.isEmpty {
                    Text(verbatim: run.displayMessage)
                        .foregroundStyle(.secondary)
                }
            }
            if let calibration = link.wheelCalibration {
                CalibrationResult(calibration: calibration)
            }
        } header: {
            Text("Calibrate Wheels")
        } footer: {
            VStack(alignment: .leading, spacing: Spacing.small) {
                Text(
                    "Place the robot on the poster near the start line, with about 30 cm free all around. It drives short test moves on the spot and measures them with the camera, which needs the printed pattern: plain white does not work.",
                )
                if let blocker, calibrationRun.map(\.phase.isFinal) ?? true {
                    Text(blocker)
                }
            }
        }
        .sensoryFeedback(.start, trigger: startTaps)
    }

    private var calibratePreset: RunPreset? {
        link.presets.first { $0.mode == RunPreset.Mode.calibrate }
    }

    /// The latest run, when it is a calibration.
    private var calibrationRun: RunStatus? {
        guard let run = link.run, let preset = calibratePreset, run.preset == preset.name else { return nil }
        return run
    }

    /// Why a calibration cannot start, or nil when it can.
    private var blocker: String? {
        if link.state != .connected {
            String(localized: "Connect to the racer to calibrate the wheels.")
        } else if calibratePreset == nil {
            String(localized: "The racer offers no wheel calibration.")
        } else if link.isEstopped {
            String(localized: "Release the emergency stop on the drive screen to calibrate.")
        } else if let run = link.run, !run.phase.isFinal {
            String(localized: "Stop the run that is going to calibrate.")
        } else {
            nil
        }
    }
}

private struct CalibrationResult: View {
    let calibration: WheelCalibration

    var body: some View {
        let duty = FloatingPointFormatStyle<Double>.number.precision(.fractionLength(2))
        LabeledContent("Left Deadband") {
            Text(calibration.leftDeadband, format: duty).monospacedDigit()
        }
        LabeledContent("Right Deadband") {
            Text(calibration.rightDeadband, format: duty).monospacedDigit()
        }
        LabeledContent("Forward") {
            Text("\(calibration.forward, format: duty) sides/s per unit of duty").monospacedDigit()
        }
        LabeledContent("Turn") {
            Text("\(calibration.turn, format: duty) rad/s per unit of wheel difference").monospacedDigit()
        }
        LabeledContent("Measured") {
            Text(Date(timeIntervalSince1970: calibration.t), format: .dateTime.month().day().hour().minute())
        }
    }
}
