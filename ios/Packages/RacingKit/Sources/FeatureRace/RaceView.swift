import RacingDesign
import RacingLink
import RacingPilotView
import RacingWire
import SwiftUI

/// Autonomous laps on the robot's onboard pilot: pick a preset, the number of laps and
/// whether to record, start, then follow the run live and read its result. The racer drives
/// the run; this screen only asks for it and stops it. Present it in a sheet over the drive
/// screen, which keeps the emergency stop. `overheadFeed` shows the racer's overhead
/// pictures at most the given height.
public struct RaceView<OverheadFeed: View>: View {
    private let link: RacerLink
    private let overheadFeed: (_ maxHeight: CGFloat?) -> OverheadFeed
    @Binding private var presetName: String
    @Binding private var laps: Int
    @Binding private var record: Bool
    /// The final run whose summary was put away for a new setup.
    @State private var dismissedRun: String?
    /// The form's height, bars included.
    @State private var pageHeight: CGFloat = 0
    @State private var liveView = LiveView.map
    @Environment(\.dismiss) private var dismiss

    public init(
        link: RacerLink,
        presetName: Binding<String>,
        laps: Binding<Int>,
        record: Binding<Bool>,
        @ViewBuilder overheadFeed: @escaping (_ maxHeight: CGFloat?) -> OverheadFeed,
    ) {
        self.link = link
        self.overheadFeed = overheadFeed
        _presetName = presetName
        _laps = laps
        _record = record
    }

    public var body: some View {
        NavigationStack {
            Form {
                if let run = link.run, !run.phase.isFinal {
                    Section {
                        Picker("Show", selection: $liveView) {
                            Text("Map").tag(LiveView.map)
                            Text("Pilot View").tag(LiveView.pilot)
                            Text("Overhead").tag(LiveView.overhead)
                        }
                        .pickerStyle(.segmented)
                        .labelsHidden()
                    }
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets())
                    switch liveView {
                    case .map:
                        RaceMapSection(link: link, runID: run.run, isLive: true, maxHeight: mapMaxHeight)
                    case .pilot:
                        RacePilotViewSection(link: link, runID: run.run, maxHeight: mapMaxHeight)
                    case .overhead:
                        Section {
                            overheadFeed(mapMaxHeight)
                                .padding(.vertical, Spacing.xSmall)
                        } header: {
                            Text("Overhead")
                        }
                    }
                    ActiveRunSections(run: run)
                } else if let run = link.run, run.run != dismissedRun, drivesLaps(run) {
                    RunSummarySections(
                        run: run,
                        lapTimes: link.lapTimes,
                        map: RaceMapSection(link: link, runID: run.run, isLive: false, maxHeight: mapMaxHeight),
                    ) { dismissedRun = run.run }
                } else {
                    RunSetupSections(link: link, presetName: $presetName, laps: $laps, record: $record)
                }
            }
            .navigationTitle("Race")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(role: .close) { dismiss() }
                }
            }
            .onGeometryChange(for: CGFloat.self) { proxy in
                proxy.size.height
            } action: { height in
                pageHeight = height
            }
            .safeAreaInset(edge: .bottom) {
                if let run = link.run, !run.phase.isFinal {
                    Button(role: .destructive) {
                        link.send(.stopRun)
                    } label: {
                        Label("Stop Run", systemImage: "stop.fill")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.large)
                    .disabled(link.state != .connected)
                    .padding(.horizontal, Spacing.large)
                    .padding(.vertical, Spacing.small)
                    .background(Color(uiColor: .systemGroupedBackground))
                }
            }
        }
    }

    /// Whether `run` drove laps; a finished watch or calibration has no result to show here.
    private func drivesLaps(_ run: RunStatus) -> Bool {
        link.presets.first { $0.name == run.preset }?.drivesLaps ?? true
    }

    /// Room for the map with the run's phase still in view, in any orientation.
    private var mapMaxHeight: CGFloat? {
        pageHeight > 0 ? pageHeight * 0.45 : nil
    }

    private enum LiveView {
        case map
        case pilot
        case overhead
    }
}

/// What the pilot of `runID` sees, reading the link's pilot view itself so only this section
/// follows every view.
private struct RacePilotViewSection: View {
    let link: RacerLink
    let runID: String
    let maxHeight: CGFloat?

    var body: some View {
        Section {
            PilotViewPanel(link.pilotView.flatMap { $0.run == runID ? $0 : nil }, sightMaxHeight: maxHeight)
                .padding(.vertical, Spacing.xSmall)
        } header: {
            Text("Pilot View")
        }
    }
}

/// Choosing a preset, laps and recording, and starting the run.
private struct RunSetupSections: View {
    let link: RacerLink
    @Binding var presetName: String
    @Binding var laps: Int
    @Binding var record: Bool
    /// The notice showing when Start was pressed, so only a refusal that came after shows.
    @State private var noticeAtStart: Int?
    @State private var startTaps = 0

    var body: some View {
        Section {
            if racePresets.isEmpty {
                Text("The racer offers no presets.")
                    .foregroundStyle(.secondary)
            } else {
                Picker("Preset", selection: selection) {
                    ForEach(racePresets) { preset in
                        VStack(alignment: .leading, spacing: Spacing.xSmall) {
                            HStack(spacing: Spacing.small) {
                                Text(verbatim: preset.name)
                                if preset.mode == RunPreset.Mode.adaptive {
                                    Text("Auto Speed")
                                        .font(.caption.weight(.medium))
                                        .foregroundStyle(.secondary)
                                        .padding(.horizontal, Spacing.small)
                                        .padding(.vertical, Spacing.xSmall / 2)
                                        .background(.quaternary, in: .capsule)
                                }
                            }
                            if !preset.description.isEmpty {
                                Text(verbatim: preset.description)
                                    .font(.footnote)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .tag(preset.name)
                    }
                }
                .pickerStyle(.inline)
                .labelsHidden()
            }
        } header: {
            Text("Preset")
        }
        Section {
            Stepper(value: $laps, in: 1 ... 5) {
                LabeledContent("Laps") {
                    Text(laps, format: .number).monospacedDigit()
                }
            }
            Toggle("Record", isOn: $record)
        } header: {
            Text("Run")
        } footer: {
            Text("Recording saves the run on the robot.")
        }
        Section {
            Button {
                guard let preset = selectedPreset else { return }
                noticeAtStart = link.notice?.id ?? 0
                startTaps += 1
                link.send(.startRun(StartRun(preset: preset.name, laps: laps, record: record)))
            } label: {
                Label("Start", systemImage: "flag.checkered")
            }
            .disabled(blocker != nil)
        } footer: {
            VStack(alignment: .leading, spacing: Spacing.small) {
                Text("Place the robot just behind the start line, facing along the track.")
                if let blocker {
                    Text(blocker)
                } else if let noticeAtStart, let notice = link.notice, notice.id != noticeAtStart {
                    Text(notice.message)
                        .foregroundStyle(.red)
                }
            }
        }
        .sensoryFeedback(.start, trigger: startTaps)
    }

    /// The presets that drive laps; calibrating and watching start elsewhere.
    private var racePresets: [RunPreset] {
        link.presets.filter(\.drivesLaps)
    }

    /// The remembered preset, or the racer's first while the remembered one is not offered.
    private var selectedPreset: RunPreset? {
        racePresets.first { $0.name == presetName } ?? racePresets.first
    }

    private var selection: Binding<String> {
        Binding { selectedPreset?.name ?? "" } set: { presetName = $0 }
    }

    /// Why Start is unavailable, or nil when it is.
    private var blocker: String? {
        if link.state != .connected {
            String(localized: "Connect to the racer to start a run.")
        } else if link.isEstopped {
            String(localized: "Release the emergency stop on the drive screen to start a run.")
        } else if racePresets.isEmpty {
            String(localized: "The racer has no presets to run.")
        } else {
            nil
        }
    }
}

/// A run in progress: what the robot is doing, its laps and times, and the pilot's view.
private struct ActiveRunSections: View {
    let run: RunStatus
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Section {
            VStack(alignment: .leading, spacing: Spacing.small) {
                Text(run.phase.title)
                    .font(.largeTitle.bold())
                    .contentTransition(.opacity)
                    .accessibilityAddTraits(.isHeader)
                if !run.displayMessage.isEmpty {
                    Text(verbatim: run.displayMessage)
                        .foregroundStyle(.secondary)
                }
                if run.phase == .placing {
                    StatusLabel(
                        run.startLine
                            ? String(localized: "Start line in view")
                            : String(localized: "Start line not in view"),
                        tone: run.startLine ? .positive : .pending,
                    )
                }
            }
            .padding(.vertical, Spacing.xSmall)
            .animation(Motion.selection(reduceMotion: reduceMotion), value: run.phase)
        } footer: {
            Text(verbatim: run.preset)
        }
        Section {
            RunTimes(run: run)
        } header: {
            Text("Progress")
        }
        Section {
            CurvatureRow(curvature: run.curvature)
            LabeledContent("Quality") {
                HStack(spacing: Spacing.small) {
                    ProgressView(value: min(max(run.quality, 0), 1))
                        .frame(maxWidth: 120)
                        .accessibilityHidden(true)
                    Text(run.quality, format: .number.precision(.fractionLength(2)))
                        .monospacedDigit()
                }
            }
        } header: {
            Text("Pilot")
        }
    }
}

/// A finished, failed or stopped run, and the way back to a new one.
private struct RunSummarySections: View {
    let run: RunStatus
    /// Lap times this phone saw, in order; see `RacerLink.lapTimes`.
    let lapTimes: [Double]
    let map: RaceMapSection
    let runAgain: () -> Void

    var body: some View {
        Section {
            VStack(alignment: .leading, spacing: Spacing.medium) {
                VStack(alignment: .leading, spacing: Spacing.xSmall) {
                    Label {
                        Text(run.phase.title)
                    } icon: {
                        Image(systemName: run.phase.symbol)
                            .foregroundStyle(run.phase == .finished ? .green : .secondary)
                    }
                    .font(.title2.bold())
                    .accessibilityAddTraits(.isHeader)
                    if !run.displayMessage.isEmpty {
                        Text(verbatim: run.displayMessage)
                            .foregroundStyle(.secondary)
                    }
                }
                if run.bestLapS > 0 {
                    VStack(alignment: .leading, spacing: 0) {
                        Text("Best Lap")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                        Text(lapTime(run.bestLapS))
                            .font(.system(.largeTitle, design: .rounded, weight: .semibold))
                            .monospacedDigit()
                    }
                    .accessibilityElement(children: .combine)
                }
            }
            .padding(.vertical, Spacing.xSmall)
        } footer: {
            Text(verbatim: run.preset)
        }
        map
        Section {
            RunTimes(run: run, showsBest: false)
        } header: {
            Text("Result")
        }
        if !lapTimes.isEmpty {
            Section {
                let best = lapTimes.min() ?? 0
                ForEach(Array(lapTimes.enumerated()), id: \.offset) { index, seconds in
                    LapRow(number: index + 1, seconds: seconds, best: best)
                }
            } header: {
                Text("Lap Times")
            } footer: {
                if lapTimes.count < run.lap {
                    Text("Laps completed while the phone was not connected are missing.")
                }
            }
        }
        Section {
            Button("Run Again", systemImage: "arrow.counterclockwise", action: runAgain)
        }
    }
}

private struct LapRow: View {
    let number: Int
    let seconds: Double
    let best: Double

    var body: some View {
        LabeledContent {
            HStack(spacing: Spacing.small) {
                if seconds == best {
                    Text("Best")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.tint)
                } else {
                    Text("\(seconds - best, format: .number.precision(.fractionLength(2)).sign(strategy: .always())) s")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                Text(lapTime(seconds))
                    .foregroundStyle(.primary)
            }
            .monospacedDigit()
        } label: {
            Text("Lap \(number)")
        }
    }
}

private struct RunTimes: View {
    let run: RunStatus
    var showsBest = true

    var body: some View {
        LabeledContent("Laps") {
            Text("\(run.lap) of \(run.laps)").monospacedDigit()
        }
        LabeledContent("Elapsed") {
            Text(lapTime(run.elapsedS)).monospacedDigit()
        }
        LabeledContent("Last Lap") {
            Text(run.lastLapS > 0 ? lapTime(run.lastLapS) : "–").monospacedDigit()
        }
        if showsBest {
            LabeledContent("Best Lap") {
                Text(run.bestLapS > 0 ? lapTime(run.bestLapS) : "–").monospacedDigit()
            }
        }
        LabeledContent("Losses") {
            Text(run.losses, format: .number).monospacedDigit()
        }
    }
}

/// Seconds as minutes, seconds and tenths, e.g. 1:05.3.
private func lapTime(_ seconds: Double) -> String {
    Duration.milliseconds(Int((seconds * 1000).rounded()))
        .formatted(.time(pattern: .minuteSecond(padMinuteToLength: 1, fractionalSecondsLength: 1)))
}

/// The pilot's latest curvature as a bar growing left or right from the centre.
private struct CurvatureRow: View {
    let curvature: Double
    /// Curvature that fills half the bar; the robot's tightest turns sit about here.
    private static let fullScale = 1.0
    @ScaledMetric(relativeTo: .body) private var barHeight: CGFloat = 6

    var body: some View {
        LabeledContent("Curve") {
            HStack(spacing: Spacing.small) {
                bar
                    .frame(maxWidth: 120)
                    .accessibilityHidden(true)
                Text(curvature, format: .number.precision(.fractionLength(2)).sign(strategy: .always()))
                    .monospacedDigit()
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text("Curve"))
        .accessibilityValue(accessibilityValue)
    }

    private var bar: some View {
        let fraction = min(max(curvature / Self.fullScale, -1), 1)
        return GeometryReader { geometry in
            let half = geometry.size.width / 2
            ZStack(alignment: .leading) {
                Capsule().fill(.quaternary)
                Capsule()
                    .fill(.tint)
                    .frame(width: abs(fraction) * half)
                    .offset(x: fraction < 0 ? half * (1 + fraction) : half)
                Rectangle()
                    .fill(.secondary)
                    .frame(width: 1)
                    .offset(x: half)
            }
        }
        .frame(height: barHeight)
    }

    private var accessibilityValue: Text {
        let amount = abs(curvature).formatted(.number.precision(.fractionLength(2)))
        if curvature > 0 { return Text("\(amount) right") }
        if curvature < 0 { return Text("\(amount) left") }
        return Text("Straight")
    }
}

private extension RunPhase {
    var title: LocalizedStringKey {
        switch self {
        case .starting: "Starting"
        case .placing: "Place the Robot"
        case .countdown: "Countdown"
        case .running: "Running"
        case .finished: "Finished"
        case .failed: "Failed"
        case .stopped: "Stopped"
        }
    }

    var symbol: String {
        switch self {
        case .finished: "flag.checkered"
        case .failed: "exclamationmark.triangle"
        case .stopped: "stop.circle"
        case .starting, .placing, .countdown, .running: "flag"
        }
    }
}

#Preview {
    RaceView(link: RacerLink(), presetName: .constant(""), laps: .constant(1), record: .constant(false)) { _ in
        Text(verbatim: "Overhead")
    }
}
