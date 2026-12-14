import FeatureControlPanel
import FeatureDrive
import RacingLink
import RacingMotion
import RacingTracking
import SwiftUI
import UIKit

@main
struct JBotRacingApp: App {
    @State private var link = RacerLink()
    @State private var motion = MotionStream(source: Self.makeMotionSource())
    @State private var tracking: any TrackingSession = Self.makeTrackingSession()

    var body: some Scene {
        WindowGroup {
            RootView(link: link, motion: motion, tracking: tracking)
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
}

private struct RootView: View {
    let link: RacerLink
    let motion: MotionStream
    let tracking: any TrackingSession

    @AppStorage("drive.stickScale") private var stickScale = 0.5
    @AppStorage("drive.turnWeight") private var turnWeight = 0.4
    @AppStorage("drive.layout") private var layout = DriveLayout.stick
    @State private var isControlsPresented = false
    /// Off at every launch: the camera and the stream start only when asked for.
    @State private var isIMUOn = false
    @State private var isTrackingOn = false

    var body: some View {
        DriveView(
            link: link,
            motion: motion,
            tracking: tracking,
            stickScale: stickScale,
            turnWeight: turnWeight,
            layout: layout,
            onOpenControls: { isControlsPresented = true },
        )
        .sheet(isPresented: $isControlsPresented) {
            ControlPanel(
                link: link,
                motion: motion,
                tracking: tracking,
                stickScale: $stickScale,
                turnWeight: $turnWeight,
                layout: $layout,
                isIMUOn: $isIMUOn,
                isTrackingOn: $isTrackingOn,
            )
            .presentationBackground(Color(uiColor: .systemGroupedBackground))
            .presentationDetents([.medium, .large])
            .presentationDragIndicator(.visible)
        }
        .task {
            if let address = RacerAddress.saved() {
                link.connect(to: address)
            }
        }
        .task(id: isIMUOn) {
            guard isIMUOn else { return }
            await motion.run { link.send($0) }
        }
        .task(id: isTrackingOn) {
            guard isTrackingOn else { return }
            await tracking.run { link.send($0) }
        }
        // The phone rides on the robot while it streams; a locked screen would stop it.
        .onChange(of: isIMUOn || isTrackingOn, initial: true) { _, isStreaming in
            UIApplication.shared.isIdleTimerDisabled = isStreaming
        }
    }
}
