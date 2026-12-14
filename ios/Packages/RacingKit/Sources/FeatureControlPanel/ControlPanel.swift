import RacingLink
import RacingMotion
import RacingTracking
import RacingWire
import SwiftUI

/// The racer and the phone's settings: connection, drive tuning, recording and the phone's
/// sensors. Present it in a sheet over the drive screen, which keeps the emergency stop.
public struct ControlPanel: View {
    private let link: RacerLink
    private let motion: MotionStream
    private let tracking: any TrackingSession
    private let settings: DriveSettings
    private let onOpenRace: () -> Void
    private let onOpenOverhead: () -> Void
    @Binding private var isIMUOn: Bool
    @Binding private var isTrackingOn: Bool
    @Environment(\.dismiss) private var dismiss

    public init(
        link: RacerLink,
        motion: MotionStream,
        tracking: any TrackingSession,
        settings: DriveSettings,
        isIMUOn: Binding<Bool>,
        isTrackingOn: Binding<Bool>,
        onOpenRace: @escaping () -> Void,
        onOpenOverhead: @escaping () -> Void,
    ) {
        self.link = link
        self.motion = motion
        self.tracking = tracking
        self.settings = settings
        self.onOpenRace = onOpenRace
        self.onOpenOverhead = onOpenOverhead
        _isIMUOn = isIMUOn
        _isTrackingOn = isTrackingOn
    }

    public var body: some View {
        NavigationStack {
            Form {
                ConnectionSection(link: link)
                Section {
                    NavigationLink {
                        DriveTuningForm(link: link, settings: settings, onOpenRace: onOpenRace)
                    } label: {
                        Label("Drive Tuning", systemImage: "dial.medium")
                    }
                } footer: {
                    Text("Stick feel, max duty, the wheel ramp, wheel calibration and the onboard pilot’s presets.")
                }
                RecordSection(link: link)
                SensorsSection(
                    link: link,
                    motion: motion,
                    tracking: tracking,
                    isIMUOn: $isIMUOn,
                    isTrackingOn: $isTrackingOn,
                )
                Section {
                    Button(action: onOpenOverhead) {
                        Label("Overhead Camera", systemImage: "camera.viewfinder")
                    }
                } footer: {
                    Text(
                        "Put this phone on a stand above the track: it sends its ultra-wide camera to the racer, which records it with each run. Turns the phone’s sensors off.",
                    )
                }
            }
            .navigationTitle("Controls")
            .navigationBarTitleDisplayMode(.inline)
            .scrollDismissesKeyboard(.interactively)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(role: .close) { dismiss() }
                }
            }
        }
    }
}
