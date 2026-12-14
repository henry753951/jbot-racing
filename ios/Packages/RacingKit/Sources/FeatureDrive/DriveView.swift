import RacingDesign
import RacingLink
import RacingMotion
import RacingTracking
import RacingWire
import SwiftUI

/// Main screen: the robot's camera full-bleed under the status bar, with a minimal HUD
/// over it: connection, recording and sensor chips, the racer's notices, the drive stick,
/// the applied wheel duty and the emergency stop.
///
/// Drives repeat while the stick is held and end with one stop when it is let go, the
/// app leaves the foreground, the connection drops, the e-stop latches or the screen goes.
public struct DriveView: View {
    private let link: RacerLink
    private let motion: MotionStream
    private let tracking: any TrackingSession
    /// Duty at full stick, in (0, 1].
    private let stickScale: Double
    private let onOpenControls: () -> Void
    @State private var sender: DriveSender
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public init(
        link: RacerLink,
        motion: MotionStream,
        tracking: any TrackingSession,
        stickScale: Double,
        onOpenControls: @escaping () -> Void,
    ) {
        self.link = link
        self.motion = motion
        self.tracking = tracking
        self.stickScale = stickScale
        self.onOpenControls = onOpenControls
        _sender = State(initialValue: DriveSender { [link] drive in link.send(.manualDrive(drive)) })
    }

    public var body: some View {
        RacerCameraView(link: link)
            .ignoresSafeArea()
            .overlay { hud }
            .persistentSystemOverlays(.hidden)
            .onChange(of: scenePhase) { _, phase in
                if phase != .active { sender.release() }
            }
            .onChange(of: canDrive) { _, canDrive in
                if !canDrive { sender.release() }
            }
            .onDisappear { sender.release() }
            // The phone may be on the robot or in another hand when someone stops it.
            .sensoryFeedback(.warning, trigger: link.isEstopped) { _, latched in latched }
    }

    private var canDrive: Bool {
        link.state == .connected && !link.isEstopped
    }

    private var hud: some View {
        VStack(spacing: Spacing.medium) {
            HStack(alignment: .top, spacing: Spacing.small) {
                GlassIconButton("Controls", systemImage: "slider.horizontal.3", action: onOpenControls)
                Spacer(minLength: Spacing.small)
                VStack(alignment: .trailing, spacing: Spacing.small) {
                    ConnectionChip(link: link)
                    RecordingChip(link: link)
                    SensorChips(motion: motion, tracking: tracking)
                }
                .animation(Motion.selection(reduceMotion: reduceMotion), value: link.state)
            }
            NoticeBanner(link: link)
            Spacer(minLength: 0)
            HStack(alignment: .bottom, spacing: Spacing.medium) {
                GlassJoystick("Drive") { deflection in
                    if let deflection {
                        sender.hold(Drive(throttle: deflection.y, turn: deflection.x, scale: stickScale))
                    } else {
                        sender.release()
                    }
                }
                .disabled(!canDrive)
                .padding(.leading, Spacing.small)
                Spacer(minLength: 0)
                VStack(alignment: .trailing, spacing: Spacing.medium) {
                    DutyReadout(link: link)
                    EstopButton(isLatched: link.isEstopped) {
                        sender.release()
                        link.engageEstop()
                    } release: {
                        link.releaseEstop()
                    }
                    .disabled(link.state != .connected)
                }
                .frame(maxWidth: 200)
            }
        }
        .padding(.horizontal, Spacing.large)
        .padding(.vertical, Spacing.small)
        // Every row must fit the narrowest phone; past this the HUD would outgrow the screen.
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
    }
}

#Preview {
    DriveView(
        link: RacerLink(),
        motion: MotionStream(source: SimulatedMotionSource()),
        tracking: SimulatedTrackingSession(),
        stickScale: 0.5,
    ) {}
}
