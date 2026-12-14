import RacingDesign
import RacingLink
import RacingPilotView
import RacingWire
import SwiftUI

/// What the pilot of the current run sees, in a panel over the camera. Reads the link's
/// pilot view itself, so only this panel follows every view.
struct PilotViewOverlay: View {
    let link: RacerLink
    /// The tallest the picture may be.
    let sightMaxHeight: CGFloat
    let onClose: () -> Void

    var body: some View {
        HUDPanel(padding: Spacing.medium) {
            VStack(alignment: .leading, spacing: Spacing.small) {
                HStack(spacing: Spacing.small) {
                    Text("Pilot View")
                        .font(.headline)
                        .accessibilityAddTraits(.isHeader)
                    if let run = link.run, !run.phase.isFinal {
                        Text(verbatim: run.preset)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                    }
                    Spacer(minLength: Spacing.small)
                    Button(action: onClose) {
                        Image(systemName: "xmark")
                            .font(.subheadline.weight(.semibold))
                    }
                    .buttonStyle(.bordered)
                    .buttonBorderShape(.circle)
                    .controlSize(.small)
                    .accessibilityLabel(Text("Close Pilot View"))
                }
                PilotViewPanel(view, placeholder: placeholder, sightMaxHeight: sightMaxHeight)
            }
        }
    }

    /// The current run's view, also once that run is over.
    private var view: PilotView? {
        guard let run = link.run, let view = link.pilotView, view.run == run.run else { return nil }
        return view
    }

    private var placeholder: LocalizedStringKey {
        let isRunGoing = link.run.map { !$0.phase.isFinal } ?? false
        if link.state != .connected {
            return "Connect to the racer to see what the pilot sees."
        } else if !isRunGoing, !link.presets.contains(where: { $0.mode == RunPreset.Mode.watch }) {
            return "The racer offers no preset to watch with."
        } else if !isRunGoing, link.isEstopped {
            return "Release the emergency stop to watch."
        } else if let run = link.run, run.phase.isFinal {
            return "The pilot stopped watching."
        } else {
            return "Waiting for the pilot’s view…"
        }
    }
}

/// While `isActive`, keeps the racer's watch preset running when no other run is: starts it
/// once the racer can (connected, e-stop released, no run going) and stops the run it started
/// when `isActive` ends. It starts at most once per activation, so a watch run that fails is
/// not retried in a loop. The watch pilot never drives, so manual driving goes on.
struct WatchRunKeeper: View {
    let link: RacerLink
    let isActive: Bool
    /// The preset this keeper started, until it is stopped or `isActive` ends.
    @State private var started: String?

    var body: some View {
        Color.clear
            .onChange(of: canStart, initial: true) { _, canStart in
                if canStart { start() }
            }
            .onChange(of: isActive) { _, isActive in
                if !isActive { stop() }
            }
            .onDisappear { stop() }
    }

    private var watchPreset: RunPreset? {
        link.presets.first { $0.mode == RunPreset.Mode.watch }
    }

    private var canStart: Bool {
        isActive && started == nil && watchPreset != nil && link.state == .connected && !link.isEstopped
            && (link.run?.phase.isFinal ?? true)
    }

    private func start() {
        guard let preset = watchPreset,
              link.send(.startRun(StartRun(preset: preset.name, laps: 1, record: false)))
        else { return }
        started = preset.name
    }

    private func stop() {
        defer { started = nil }
        guard let started, let run = link.run, !run.phase.isFinal, run.preset == started else { return }
        link.send(.stopRun)
    }
}
