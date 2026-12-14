import RacingDesign
import RacingLink
import RacingMotion
import RacingTracking
import SwiftUI

/// Whether the racer can be reached and its camera delivers, at the state rate, so it
/// reads the link in its own view.
struct ConnectionChip: View {
    let link: RacerLink

    var body: some View {
        switch link.state {
        case .connected:
            let fps = link.latest?.cameraFps
            StatusChip(
                [link.hello?.name ?? String(localized: "Racer"), fps.map { fps in
                    String(localized: "\(fps, format: .number.precision(.fractionLength(0))) fps")
                }].compactMap(\.self).joined(separator: " · "),
                tone: .positive,
                warning: fps == 0 ? String(localized: "No Camera") : nil,
            )
        case .connecting:
            StatusChip(String(localized: "Connecting…"), tone: .pending)
        case .waitingToRetry:
            StatusChip(String(localized: "Reconnecting…"), tone: .pending)
        case .disconnected:
            StatusChip(
                link.address == nil ? String(localized: "No Racer") : String(localized: "Disconnected"),
                tone: .neutral,
            )
        }
    }
}

struct RecordingChip: View {
    let link: RacerLink

    var body: some View {
        if let run = link.latest?.recording, let frames = link.latest?.recordedFrames {
            StatusChip(
                String(localized: "\(run) · \(frames, format: .number) frames"),
                tone: .negative,
            )
            .accessibilityLabel(Text("Recording \(run), \(frames) frames"))
            .transition(.opacity)
        }
    }
}

/// The phone's own sensors while they stream, so it is clear they are working.
struct SensorChips: View {
    let motion: MotionStream
    let tracking: any TrackingSession

    var body: some View {
        if motion.isRunning {
            StatusChip(yawTitle, tone: .positive)
                .transition(.opacity)
        }
        if tracking.state != .off {
            StatusChip(trackingTitle, tone: tracking.quality == .normal ? .positive : .pending)
                .transition(.opacity)
        }
    }

    private var yawTitle: String {
        guard let yawRate = motion.yawRate else { return String(localized: "IMU") }
        let degrees = Measurement(value: yawRate, unit: UnitAngle.radians).converted(to: .degrees).value
        return String(
            localized: "IMU · \(degrees, format: .number.precision(.fractionLength(0)).sign(strategy: .always()))°/s",
        )
    }

    private var trackingTitle: String {
        guard tracking.state == .running else { return String(localized: "Tracking…") }
        let markers = tracking.visibleMarkers.count
        let rate =
            String(localized: "Tracking · \(tracking.poseRate, format: .number.precision(.fractionLength(0))) Hz")
        switch markers {
        case 0: return rate
        case 1: return String(localized: "\(rate) · 1 code")
        default: return String(localized: "\(rate) · \(markers) codes")
        }
    }
}

/// The duty the motors have now, after the racer's safety rules.
struct DutyReadout: View {
    let link: RacerLink

    var body: some View {
        if let state = link.latest {
            HUDPanel(padding: Spacing.medium) {
                VStack(alignment: .leading, spacing: Spacing.small) {
                    DutyRow(side: "L", duty: state.left)
                    DutyRow(side: "R", duty: state.right)
                }
            }
            .transition(.opacity)
        }
    }
}

private struct DutyRow: View {
    let side: String
    /// Applied duty in -1...1.
    let duty: Double

    var body: some View {
        HStack(spacing: Spacing.small) {
            Text(verbatim: side)
                .font(.footnote.monospaced().weight(.semibold))
                .foregroundStyle(.secondary)
            DutyBar(duty: duty)
            Text(duty.formatted(.number.precision(.fractionLength(2)).sign(strategy: .always())))
                .font(.footnote.monospaced())
                .frame(minWidth: 44, alignment: .trailing)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(side == "L" ? Text("Left wheel duty") : Text("Right wheel duty"))
        .accessibilityValue(Text(duty, format: .percent.precision(.fractionLength(0))))
    }
}

/// A bar growing left or right from the centre with the duty's sign.
private struct DutyBar: View {
    let duty: Double

    var body: some View {
        Canvas { context, size in
            let track = Path(roundedRect: CGRect(origin: .zero, size: size), cornerRadius: size.height / 2)
            context.fill(track, with: .color(.primary.opacity(0.12)))
            let half = size.width / 2
            let length = half * CGFloat(min(abs(duty), 1))
            let bar = CGRect(x: duty < 0 ? half - length : half, y: 0, width: length, height: size.height)
            context.fill(Path(roundedRect: bar, cornerRadius: size.height / 2), with: .color(.primary.opacity(0.85)))
            context.fill(
                Path(CGRect(x: half - 0.5, y: 0, width: 1, height: size.height)),
                with: .color(.primary.opacity(0.4)),
            )
        }
        .frame(height: 6)
    }
}

/// The racer's refusals, briefly, in the HUD's notice style; VoiceOver announces them.
struct NoticeBanner: View {
    let link: RacerLink
    @State private var shownID: Notice.ID?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private static let shownFor = Duration.seconds(4)

    var body: some View {
        Group {
            if let notice = link.notice, notice.id == shownID {
                Label(text(notice), systemImage: "exclamationmark.triangle.fill")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.white)
                    .lineLimit(3)
                    .padding(.horizontal, Spacing.medium).padding(.vertical, Spacing.small)
                    .background(.black.opacity(0.74), in: .rect(cornerRadius: Spacing.medium))
                    .allowsHitTesting(false)
                    .transition(.opacity)
            }
        }
        .animation(Motion.panel(reduceMotion: reduceMotion), value: shownID)
        .task(id: link.notice?.id) {
            guard let notice = link.notice else { return }
            shownID = notice.id
            AccessibilityNotification.Announcement(text(notice)).post()
            try? await Task.sleep(for: Self.shownFor)
            guard !Task.isCancelled else { return }
            shownID = nil
        }
    }

    private func text(_ notice: Notice) -> String {
        let message = notice.message.prefix(1).uppercased() + notice.message.dropFirst()
        return notice.count > 1 ? String(localized: "\(message) (×\(notice.count))") : message
    }
}
