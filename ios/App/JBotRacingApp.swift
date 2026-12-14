import FeatureControlPanel
import FeatureDrive
import FeatureOverhead
import FeatureRace
import RacingLink
import RacingMotion
import RacingTracking
import RacingWire
import SwiftUI
import UIKit

@main
struct JBotRacingApp: App {
    @State private var link = RacerLink()
    @State private var motion = MotionStream(source: Self.makeMotionSource())
    @State private var tracking: any TrackingSession = Self.makeTrackingSession()
    private let overheadCamera = Self.makeOverheadCamera()

    var body: some Scene {
        WindowGroup {
            RootView(link: link, motion: motion, tracking: tracking, overheadCamera: overheadCamera)
        }
    }

    /// The simulator has no motion sensor or world tracking; there both are scripted.
    private static func makeMotionSource() -> any MotionSource {
        #if targetEnvironment(simulator)
            SimulatedMotionSource()
        #else
            CoreMotionSource()
        #endif
    }

    @MainActor
    private static func makeTrackingSession() -> any TrackingSession {
        #if targetEnvironment(simulator)
            SimulatedTrackingSession()
        #else
            ARKitTrackingSession()
        #endif
    }

    private static func makeOverheadCamera() -> any OverheadCamera {
        #if targetEnvironment(simulator)
            SimulatedOverheadCamera()
        #else
            DeviceOverheadCamera()
        #endif
    }
}

private struct RootView: View {
    let link: RacerLink
    let motion: MotionStream
    let tracking: any TrackingSession
    let overheadCamera: any OverheadCamera

    @AppStorage("drive.stickScale") private var stickScale = 0.5
    @AppStorage("drive.turnWeight") private var turnWeight = 0.4
    @AppStorage("drive.throttleExpo") private var throttleExpo = 0.6
    @AppStorage("drive.manualRise") private var manualRise = SetManualRise.racerDefault
    @AppStorage("drive.layout") private var layout = DriveLayout.stick
    @AppStorage("race.preset") private var racePreset = ""
    @AppStorage("race.laps") private var raceLaps = 1
    @AppStorage("race.record") private var raceRecord = false
    @State private var sheet: Sheet?
    /// The sheet to show once the current one is gone, since one sheet replaces another
    /// only after the first has been dismissed.
    @State private var nextSheet: Sheet?
    @Namespace private var tuningTransition
    /// Off at every launch: the camera and the stream start only when asked for.
    @State private var isIMUOn = false
    @State private var isTrackingOn = false
    @State private var isOverheadOn = false
    /// Whether the overhead camera opens once the current sheet is gone.
    @State private var opensOverheadNext = false

    private enum Sheet: Identifiable {
        case controls
        case tuning
        case race

        var id: Self {
            self
        }
    }

    var body: some View {
        DriveView(
            link: link,
            motion: motion,
            tracking: tracking,
            stickScale: stickScale,
            turnWeight: turnWeight,
            throttleExpo: throttleExpo,
            layout: layout,
            tuningNamespace: tuningTransition,
            onOpenControls: { sheet = .controls },
            onOpenTuning: { sheet = .tuning },
            onOpenRace: { sheet = .race },
        )
        .sheet(item: $sheet, onDismiss: showNextSheet) { sheet in
            switch sheet {
            case .controls:
                ControlPanel(
                    link: link,
                    motion: motion,
                    tracking: tracking,
                    settings: driveSettings,
                    isIMUOn: $isIMUOn,
                    isTrackingOn: $isTrackingOn,
                    onOpenRace: openRaceFromSheet,
                    onOpenOverhead: openOverheadFromSheet,
                )
                .presentationBackground(Color(uiColor: .systemGroupedBackground))
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
            case .tuning:
                DriveTuningPanel(link: link, settings: driveSettings, onOpenRace: openRaceFromSheet)
                    .presentationBackground(Color(uiColor: .systemGroupedBackground))
                    .presentationDetents([.medium, .large])
                    .presentationDragIndicator(.visible)
                    .navigationTransition(.zoom(sourceID: DriveView.tuningTransitionID, in: tuningTransition))
            case .race:
                RaceView(link: link, presetName: $racePreset, laps: $raceLaps, record: $raceRecord) { maxHeight in
                    OverheadFeed(link: link, maxHeight: maxHeight)
                }
                .presentationBackground(Color(uiColor: .systemGroupedBackground))
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
            }
        }
        .fullScreenCover(isPresented: $isOverheadOn) {
            OverheadCameraView(link: link, camera: overheadCamera)
        }
        .task {
            if let address = RacerAddress.saved() {
                link.connect(to: address)
            }
        }
        // The racer starts every connection at its own wheel ramp and does not report it.
        .onChange(of: link.state == .connected, initial: true) { _, isConnected in
            if isConnected { sendManualRise() }
        }
        .onChange(of: manualRise) { sendManualRise() }
        // An overhead phone stands still above the track, and ARKit would take its camera.
        .task(id: isIMUOn && !isOverheadOn) {
            guard isIMUOn, !isOverheadOn else { return }
            await motion.run { link.send($0) }
        }
        .task(id: isTrackingOn && !isOverheadOn) {
            guard isTrackingOn, !isOverheadOn else { return }
            await tracking.run { link.send($0) }
        }
        // The phone rides on the robot while it streams, or stands above the track; a locked
        // screen would stop either.
        .onChange(of: isIMUOn || isTrackingOn || isOverheadOn, initial: true) { _, isStreaming in
            UIApplication.shared.isIdleTimerDisabled = isStreaming
        }
    }

    private var driveSettings: DriveSettings {
        DriveSettings(
            layout: $layout,
            stickScale: $stickScale,
            turnWeight: $turnWeight,
            throttleExpo: $throttleExpo,
            manualRise: $manualRise,
        )
    }

    private func sendManualRise() {
        link.send(.setManualRise(SetManualRise(perS: manualRise)))
    }

    private func openRaceFromSheet() {
        nextSheet = .race
        sheet = nil
    }

    /// Turns the phone's sensors off first, so ARKit has let go of the camera by the time
    /// the overhead camera opens.
    private func openOverheadFromSheet() {
        isIMUOn = false
        isTrackingOn = false
        opensOverheadNext = true
        sheet = nil
    }

    private func showNextSheet() {
        sheet = nextSheet
        nextSheet = nil
        if opensOverheadNext {
            opensOverheadNext = false
            isOverheadOn = true
        }
    }
}
