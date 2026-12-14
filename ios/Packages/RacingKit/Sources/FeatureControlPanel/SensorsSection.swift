import RacingDesign
import RacingLink
import RacingMotion
import RacingTracking
import SwiftUI

/// The phone as a sensor on the robot: CoreMotion samples, and ARKit's pose with the
/// printed codes it sees, streamed to the racer.
struct SensorsSection: View {
    let link: RacerLink
    let motion: MotionStream
    let tracking: any TrackingSession
    @Binding var isIMUOn: Bool
    @Binding var isTrackingOn: Bool
    @Environment(\.openURL) private var openURL

    var body: some View {
        Section {
            Toggle(isOn: $isIMUOn) {
                Label("IMU", systemImage: "gyroscope")
            }
            .disabled(!motion.isAvailable)
            if motion.isRunning {
                YawRateRow(motion: motion)
            }
            Toggle(isOn: $isTrackingOn) {
                Label("Tracking", systemImage: "move.3d")
            }
            if isTrackingOn {
                TrackingRows(tracking: tracking)
            }
        } header: {
            Text("Phone Sensors")
        } footer: {
            VStack(alignment: .leading, spacing: Spacing.small) {
                if tracking.state == .cameraDenied {
                    Text("Camera access is off for JBot Racing, so it can’t track. Turn it on in Settings.")
                    Button("Open Settings") {
                        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                    }
                    .font(.footnote.weight(.semibold))
                } else if !motion.isAvailable {
                    Text("This device has no motion sensor.")
                }
                Text(
                    link.state == .connected
                        ? "Streams to the racer with the phone on the robot, and keeps the screen awake. Tracking uses the back camera."
                        : "Connect to the racer to stream. Tracking uses the back camera.",
                )
            }
        }
    }
}

/// At the readout rate, so it lives in its own view.
private struct YawRateRow: View {
    let motion: MotionStream

    var body: some View {
        LabeledContent("Yaw Rate") {
            if let yawRate = motion.yawRate {
                let degrees = Measurement(value: yawRate, unit: UnitAngle.radians).converted(to: .degrees).value
                Text("\(degrees, format: .number.precision(.fractionLength(1)).sign(strategy: .always())) °/s")
                    .monospacedDigit()
            } else {
                Text("–")
            }
        }
    }
}

private struct TrackingRows: View {
    let tracking: any TrackingSession

    var body: some View {
        LabeledContent("State") {
            StatusLabel(stateTitle, tone: tone)
        }
        if tracking.state == .running {
            LabeledContent("Pose Rate") {
                Text("\(tracking.poseRate, format: .number.precision(.fractionLength(0))) Hz")
                    .monospacedDigit()
            }
            LabeledContent("Codes Seen") {
                if tracking.visibleMarkers.isEmpty {
                    Text("None")
                } else {
                    Text(verbatim: tracking.visibleMarkers.joined(separator: ", "))
                        .multilineTextAlignment(.trailing)
                }
            }
        }
    }

    private var stateTitle: String {
        switch tracking.state {
        case .off: return String(localized: "Off")
        case .starting: return String(localized: "Starting…")
        case .interrupted: return String(localized: "Paused")
        case .cameraDenied: return String(localized: "No Camera Access")
        case .unsupported: return String(localized: "Not Supported")
        case let .failed(message): return message
        case .running: break
        }
        switch tracking.quality {
        case .normal: return String(localized: "Normal")
        case .notAvailable, nil: return String(localized: "Not Available")
        case .limited(.initializing): return String(localized: "Limited: Starting")
        case .limited(.excessiveMotion): return String(localized: "Limited: Moving Too Fast")
        case .limited(.insufficientFeatures): return String(localized: "Limited: Not Enough Detail")
        case .limited(.relocalizing): return String(localized: "Limited: Relocalizing")
        }
    }

    private var tone: StatusTone {
        switch tracking.state {
        case .off, .interrupted: .neutral
        case .starting: .pending
        case .cameraDenied, .unsupported, .failed: .negative
        case .running: tracking.quality == .normal ? .positive : .pending
        }
    }
}
