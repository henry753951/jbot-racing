import RacingDesign
import RacingLink
import RacingMotion
import RacingTracking
import RacingWire
import SwiftUI

/// Main screen: the robot's camera full-bleed under the status bar, with a minimal HUD
/// over it: connection, recording and sensor chips, the racer's notices, the drive stick,
/// the applied wheel duty and the emergency stop. The pilot view opens over it; while it is
/// open the racer's watch pilot runs if no other run is going, and the stick keeps driving.
///
/// Drives repeat while the stick is held and end with one stop when it is let go, the
/// app leaves the foreground, the connection drops, the e-stop latches or the screen goes.
public struct DriveView: View {
    private let link: RacerLink
    private let motion: MotionStream
    private let tracking: any TrackingSession
    /// Duty at full stick, in (0, 1].
    private let stickScale: Double
    /// Steering against the throttle, in [0, 1]; see `Drive(throttle:turn:scale:turnWeight:throttleExpo:)`.
    private let turnWeight: Double
    /// How much the throttle is bent toward slow, in [0, 1]; see `Drive.throttleCurve`.
    private let throttleExpo: Double
    private let layout: DriveLayout
    /// The namespace in which the wheel duty readout is the source of `tuningTransitionID`,
    /// for a zoom transition into what `onOpenTuning` presents.
    private let tuningNamespace: Namespace.ID
    private let onOpenControls: () -> Void
    private let onOpenTuning: () -> Void
    private let onOpenRace: () -> Void
    @State private var sender: DriveSender
    /// The split layout's two controls, each nil while its thumb is off it.
    @State private var throttle: Double?
    @State private var turn: Double?
    @State private var isPilotViewOpen = false
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.verticalSizeClass) private var verticalSizeClass
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public init(
        link: RacerLink,
        motion: MotionStream,
        tracking: any TrackingSession,
        stickScale: Double,
        turnWeight: Double,
        throttleExpo: Double,
        layout: DriveLayout,
        tuningNamespace: Namespace.ID,
        onOpenControls: @escaping () -> Void,
        onOpenTuning: @escaping () -> Void,
        onOpenRace: @escaping () -> Void,
    ) {
        self.link = link
        self.motion = motion
        self.tracking = tracking
        self.stickScale = stickScale
        self.turnWeight = turnWeight
        self.throttleExpo = throttleExpo
        self.layout = layout
        self.tuningNamespace = tuningNamespace
        self.onOpenControls = onOpenControls
        self.onOpenTuning = onOpenTuning
        self.onOpenRace = onOpenRace
        _sender = State(initialValue: DriveSender { [link] drive in link.send(.manualDrive(drive)) })
    }

    public var body: some View {
        RacerCameraView(link: link)
            .ignoresSafeArea()
            .overlay { hud }
            .background { WatchRunKeeper(link: link, isActive: isPilotViewOpen) }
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

    /// The source id of the wheel duty readout in `tuningNamespace`.
    public static let tuningTransitionID = "drive.tuning"

    private var canDrive: Bool {
        link.state == .connected && !link.isEstopped
    }

    private var hud: some View {
        VStack(spacing: Spacing.medium) {
            HStack(alignment: .top, spacing: Spacing.small) {
                GlassIconButton("Controls", systemImage: "slider.horizontal.3", action: onOpenControls)
                GlassIconButton("Race", systemImage: "flag.checkered", action: onOpenRace)
                GlassIconButton("Pilot View", systemImage: isPilotViewOpen ? "eye.fill" : "eye") {
                    isPilotViewOpen.toggle()
                }
                .accessibilityAddTraits(isPilotViewOpen ? .isSelected : [])
                Spacer(minLength: Spacing.small)
                VStack(alignment: .trailing, spacing: Spacing.small) {
                    ConnectionChip(link: link)
                    RecordingChip(link: link)
                    SensorChips(motion: motion, tracking: tracking)
                }
                .animation(Motion.selection(reduceMotion: reduceMotion), value: link.state)
            }
            NoticeBanner(link: link)
            if isPilotViewOpen, verticalSizeClass != .compact {
                pilotView(sightMaxHeight: 220)
            }
            Spacer(minLength: 0)
            HStack(alignment: .bottom, spacing: Spacing.medium) {
                switch layout {
                case .stick:
                    GlassJoystick("Drive") { deflection in
                        if let deflection {
                            drive(throttle: deflection.y, turn: deflection.x)
                        } else {
                            sender.release()
                        }
                    }
                    .disabled(!canDrive)
                    .padding(.leading, Spacing.small)
                case .split:
                    GlassAxisPad("Throttle", axis: .vertical) { value in
                        throttle = value
                        driveSplit()
                    }
                    .disabled(!canDrive)
                    .padding(.leading, Spacing.small)
                }
                Spacer(minLength: 0)
                if isPilotViewOpen, verticalSizeClass == .compact {
                    pilotView(sightMaxHeight: 150)
                    Spacer(minLength: 0)
                }
                VStack(alignment: .trailing, spacing: Spacing.medium) {
                    Button(action: onOpenTuning) {
                        DutyReadout(link: link)
                    }
                    .buttonStyle(.plain)
                    .matchedTransitionSource(id: Self.tuningTransitionID, in: tuningNamespace)
                    .accessibilityHint(Text("Opens drive tuning."))
                    EstopButton(isLatched: link.isEstopped) {
                        sender.release()
                        link.engageEstop()
                    } release: {
                        link.releaseEstop()
                    }
                    .disabled(link.state != .connected)
                    if layout == .split {
                        GlassAxisPad("Steering", axis: .horizontal) { value in
                            turn = value
                            driveSplit()
                        }
                        .disabled(!canDrive)
                    }
                }
                .frame(maxWidth: layout == .split ? 260 : 200)
            }
        }
        .padding(.horizontal, Spacing.large)
        .padding(.vertical, Spacing.small)
        .animation(Motion.panel(reduceMotion: reduceMotion), value: isPilotViewOpen)
        // Every row must fit the narrowest phone; past this the HUD would outgrow the screen.
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
    }

    private func pilotView(sightMaxHeight: CGFloat) -> some View {
        PilotViewOverlay(link: link, sightMaxHeight: sightMaxHeight) { isPilotViewOpen = false }
            .frame(maxWidth: 420)
            .transition(.opacity)
    }

    private func drive(throttle: Double, turn: Double) {
        sender.hold(Drive(
            throttle: throttle,
            turn: turn,
            scale: stickScale,
            turnWeight: turnWeight,
            throttleExpo: throttleExpo,
        ))
    }

    /// Drives while either thumb is on its control; letting go of both stops.
    private func driveSplit() {
        if throttle == nil, turn == nil {
            sender.release()
        } else {
            drive(throttle: throttle ?? 0, turn: turn ?? 0)
        }
    }
}

#Preview {
    @Previewable @Namespace var tuning
    DriveView(
        link: RacerLink(),
        motion: MotionStream(source: SimulatedMotionSource()),
        tracking: SimulatedTrackingSession(),
        stickScale: 0.5,
        turnWeight: 0.4,
        throttleExpo: 0.6,
        layout: .split,
        tuningNamespace: tuning,
        onOpenControls: {},
        onOpenTuning: {},
        onOpenRace: {},
    )
}
