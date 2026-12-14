import RacingDesign
import RacingLink
import RacingMotion
import RacingTracking
import RacingWire
import SwiftUI

/// The racer and the phone's settings: connection, duty limits, recording and the phone's
/// sensors, with the emergency stop pinned below so it stays in reach. Present it in a
/// sheet over the drive screen.
public struct ControlPanel: View {
    private let link: RacerLink
    private let motion: MotionStream
    private let tracking: any TrackingSession
    @Binding private var stickScale: Double
    @Binding private var turnWeight: Double
    @Binding private var layout: DriveLayout
    @Binding private var isIMUOn: Bool
    @Binding private var isTrackingOn: Bool
    @Environment(\.dismiss) private var dismiss

    public init(
        link: RacerLink,
        motion: MotionStream,
        tracking: any TrackingSession,
        stickScale: Binding<Double>,
        turnWeight: Binding<Double>,
        layout: Binding<DriveLayout>,
        isIMUOn: Binding<Bool>,
        isTrackingOn: Binding<Bool>,
    ) {
        self.link = link
        self.motion = motion
        self.tracking = tracking
        _stickScale = stickScale
        _turnWeight = turnWeight
        _layout = layout
        _isIMUOn = isIMUOn
        _isTrackingOn = isTrackingOn
    }

    public var body: some View {
        NavigationStack {
            Form {
                ConnectionSection(link: link)
                Section {
                    MaxDutyRow(link: link)
                    Picker("Controls", selection: $layout) {
                        Text("Stick").tag(DriveLayout.stick)
                        Text("Throttle + Steering").tag(DriveLayout.split)
                    }
                    VStack(alignment: .leading) {
                        LabeledContent("Stick Scale") {
                            Text(stickScale, format: .percent.precision(.fractionLength(0)))
                                .monospacedDigit()
                        }
                        Slider(value: $stickScale, in: 0.1 ... 1, step: 0.05) {
                            Text("Stick Scale")
                        }
                    }
                    VStack(alignment: .leading) {
                        LabeledContent("Steering") {
                            Text(turnWeight, format: .percent.precision(.fractionLength(0)))
                                .monospacedDigit()
                        }
                        Slider(value: $turnWeight, in: 0.1 ... 1, step: 0.05) {
                            Text("Steering")
                        }
                    }
                } header: {
                    Text("Driving")
                } footer: {
                    Text(
                        "Max duty is the racer’s limit for every client. Stick scale is the duty this stick asks for at full deflection. Steering is how hard a full turn steers against the throttle; small turns steer finer still.",
                    )
                }
                RecordSection(link: link)
                SensorsSection(
                    link: link,
                    motion: motion,
                    tracking: tracking,
                    isIMUOn: $isIMUOn,
                    isTrackingOn: $isTrackingOn,
                )
            }
            .navigationTitle("Controls")
            .navigationBarTitleDisplayMode(.inline)
            .scrollDismissesKeyboard(.interactively)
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
