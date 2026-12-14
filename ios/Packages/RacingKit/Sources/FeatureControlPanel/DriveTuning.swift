import RacingDesign
import RacingLink
import RacingWire
import SwiftUI

/// Everything about how the robot feels to drive, in one place: the live wheel duty, the
/// stick's feel (layout, throttle curve, steering, scale), the robot's limits (max duty,
/// wheel ramp) and the onboard pilot's presets. Present it in a sheet over the drive screen;
/// the emergency stop is pinned below.
public struct DriveTuningPanel: View {
    private let link: RacerLink
    private let settings: DriveSettings
    private let onOpenRace: () -> Void
    @Environment(\.dismiss) private var dismiss

    public init(link: RacerLink, settings: DriveSettings, onOpenRace: @escaping () -> Void) {
        self.link = link
        self.settings = settings
        self.onOpenRace = onOpenRace
    }

    public var body: some View {
        NavigationStack {
            DriveTuningForm(link: link, settings: settings, onOpenRace: onOpenRace)
                .toolbar {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button(role: .close) { dismiss() }
                    }
                }
                .safeAreaInset(edge: .bottom) {
                    EstopButton(isLatched: link.isEstopped) {
                        link.engageEstop()
                    } release: {
                        link.releaseEstop()
                    }
                    .disabled(link.state != .connected)
                    .padding(.horizontal, Spacing.large)
                    .padding(.vertical, Spacing.small)
                    .background(Color(uiColor: .systemGroupedBackground))
                }
        }
    }
}

/// The phone's driving settings, kept by the app.
public struct DriveSettings {
    @Binding public var layout: DriveLayout
    /// Duty at full stick, in (0, 1].
    @Binding public var stickScale: Double
    /// Steering against the throttle, in [0, 1].
    @Binding public var turnWeight: Double
    /// See `Drive.throttleCurve`, in [0, 1].
    @Binding public var throttleExpo: Double
    /// The wheel ramp this phone sends as `SetManualRise`, duty per second.
    @Binding public var manualRise: Double

    public init(
        layout: Binding<DriveLayout>,
        stickScale: Binding<Double>,
        turnWeight: Binding<Double>,
        throttleExpo: Binding<Double>,
        manualRise: Binding<Double>,
    ) {
        _layout = layout
        _stickScale = stickScale
        _turnWeight = turnWeight
        _throttleExpo = throttleExpo
        _manualRise = manualRise
    }
}

struct DriveTuningForm: View {
    let link: RacerLink
    let settings: DriveSettings
    let onOpenRace: () -> Void

    var body: some View {
        Form {
            Section {
                LiveWheelDuty(link: link)
            } header: {
                Text("Wheels Now")
            }
            StickSection(settings: settings)
            Section {
                MaxDutyRow(link: link)
                ManualRiseRow(manualRise: settings.$manualRise)
            } header: {
                Text("Robot")
            } footer: {
                Text(
                    "Max duty is the racer’s limit for every client. The wheel ramp limits how fast a wheel may speed up under the stick, so it grips the poster instead of spinning; the phone sends it on every connection.",
                )
            }
            Section {
                NavigationLink {
                    PresetList(link: link, onOpenRace: onOpenRace)
                } label: {
                    LabeledContent("Presets") {
                        Text(link.presets.count, format: .number).monospacedDigit()
                    }
                }
                Button("Open Race", systemImage: "flag.checkered", action: onOpenRace)
            } header: {
                Text("Onboard Pilot")
            } footer: {
                Text("The robot drives laps on its own with one of these presets.")
            }
        }
        .navigationTitle("Drive Tuning")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Reads the racer's state at its full rate, so it stays a leaf of its own.
private struct LiveWheelDuty: View {
    let link: RacerLink

    var body: some View {
        WheelDutyRows(left: link.latest?.left ?? 0, right: link.latest?.right ?? 0)
            .opacity(link.latest == nil ? 0.5 : 1)
            .padding(.vertical, Spacing.xSmall)
    }
}

private struct StickSection: View {
    let settings: DriveSettings

    var body: some View {
        Section {
            Picker("Controls", selection: settings.$layout) {
                Text("Stick").tag(DriveLayout.stick)
                Text("Throttle + Steering").tag(DriveLayout.split)
            }
            VStack(alignment: .leading, spacing: Spacing.small) {
                PercentSlider("Throttle Curve", value: settings.$throttleExpo, in: 0 ... 1)
                ThrottleCurvePlot(expo: settings.throttleExpo)
            }
            PercentSlider("Steering", value: settings.$turnWeight, in: 0.1 ... 1)
            PercentSlider("Stick Scale", value: settings.$stickScale, in: 0.1 ... 1)
        } header: {
            Text("Stick")
        } footer: {
            Text(
                "The throttle curve makes light pushes drive slowly while a full push still gives full throttle; drag the plot to try a push. Steering is how hard a full turn steers against the throttle. Stick scale is the duty at full deflection.",
            )
        }
    }
}

private struct PercentSlider: View {
    let title: LocalizedStringKey
    @Binding var value: Double
    let range: ClosedRange<Double>

    init(_ title: LocalizedStringKey, value: Binding<Double>, in range: ClosedRange<Double>) {
        self.title = title
        _value = value
        self.range = range
    }

    var body: some View {
        VStack(alignment: .leading) {
            LabeledContent(title) {
                Text(value, format: .percent.precision(.fractionLength(0)))
                    .monospacedDigit()
            }
            Slider(value: $value, in: range, step: 0.05) {
                Text(title)
            }
        }
    }
}

/// The wheel ramp on a logarithmic slider, since its useful values span two decades. The
/// stored value changes only when the slider is let go, and each change is sent.
private struct ManualRiseRow: View {
    @Binding var manualRise: Double
    @State private var draft: Double?

    private static let logRange = log10(SetManualRise.range.lowerBound) ... log10(SetManualRise.range.upperBound)

    var body: some View {
        let value = draft ?? manualRise
        VStack(alignment: .leading) {
            LabeledContent("Anti-Slip (Wheel Ramp)") {
                Text(Self.title(value)).monospacedDigit()
            }
            Slider(
                value: Binding { log10(value) } set: { draft = Self.rounded(pow(10, $0)) },
                in: Self.logRange,
            ) {
                Text("Anti-Slip (Wheel Ramp)")
            } onEditingChanged: { isEditing in
                guard !isEditing, let draft else { return }
                manualRise = draft
                self.draft = nil
            }
            .accessibilityValue(Text(Self.title(value)))
        }
    }

    /// Two significant digits, inside the range the racer accepts.
    private static func rounded(_ perS: Double) -> Double {
        let step = perS < 10 ? 0.1 : 1
        let rounded = (perS / step).rounded() * step
        return min(max(rounded, SetManualRise.range.lowerBound), SetManualRise.range.upperBound)
    }

    private static func title(_ perS: Double) -> String {
        if perS >= SetManualRise.range.upperBound { return String(localized: "Off") }
        return String(localized: "\(perS, format: .number.precision(.fractionLength(perS < 10 ? 1 : 0))) duty/s")
    }
}

/// The onboard pilot's presets as the racer offers them, read-only.
private struct PresetList: View {
    let link: RacerLink
    let onOpenRace: () -> Void

    var body: some View {
        List {
            Section {
                if link.presets.isEmpty {
                    Text(
                        link
                            .state == .connected ? "The racer offers no presets." :
                            "Connect to the racer to see its presets.",
                    )
                    .foregroundStyle(.secondary)
                }
                ForEach(link.presets) { preset in
                    VStack(alignment: .leading, spacing: Spacing.xSmall) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(verbatim: preset.name).font(.headline)
                            Spacer()
                            Text(verbatim: preset.mode)
                                .font(.caption.weight(.medium))
                                .foregroundStyle(.secondary)
                        }
                        if !preset.description.isEmpty {
                            Text(verbatim: preset.description)
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .accessibilityElement(children: .combine)
                }
            }
            Section {
                Button("Open Race", systemImage: "flag.checkered", action: onOpenRace)
            }
        }
        .navigationTitle("Presets")
    }
}

/// The racer's duty limit, as the racer reports it; a change is sent when the slider is
/// let go and shown until the racer's state catches up.
private struct MaxDutyRow: View {
    let link: RacerLink
    @State private var draft: Double?
    @State private var sent: Double?

    var body: some View {
        let value = draft ?? link.latest?.maxDuty
        VStack(alignment: .leading) {
            LabeledContent("Max Duty") {
                if let value {
                    Text(value, format: .percent.precision(.fractionLength(0)))
                        .monospacedDigit()
                } else {
                    Text("–")
                }
            }
            Slider(
                value: Binding { value ?? 0 } set: { draft = $0 },
                in: 0.05 ... 1,
                step: 0.05,
            ) {
                Text("Max Duty")
            } onEditingChanged: { isEditing in
                guard !isEditing, let draft else { return }
                if link.send(.setMaxDuty(SetMaxDuty(maxDuty: draft))) {
                    sent = draft
                } else {
                    self.draft = nil
                }
            }
            .disabled(link.latest == nil)
        }
        .task(id: sent) {
            guard sent != nil else { return }
            try? await Task.sleep(for: .seconds(1))
            guard !Task.isCancelled else { return }
            draft = nil
            sent = nil
        }
    }
}
