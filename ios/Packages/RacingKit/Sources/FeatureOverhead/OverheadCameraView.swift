import RacingDesign
import RacingLink
import RacingWire
import SwiftUI

/// This phone as the overhead camera: on a stand above the track, it sends its pictures to
/// the racer, which records them with each run and passes them on. Shows what it sends, the
/// connection and the send rate. Present it full screen; the camera runs while it is shown.
/// The app keeps the screen awake meanwhile and keeps the phone's sensors off, since ARKit
/// would take the camera.
public struct OverheadCameraView: View {
    private let link: RacerLink
    private let camera: any OverheadCamera
    @State private var preview: UIImage?
    @State private var failure: OverheadCameraError?
    /// When each of the last second's pictures went to the link, with its size in bytes.
    @State private var recentSends: [(at: ContinuousClock.Instant, bytes: Int)] = []
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL

    public init(link: RacerLink, camera: any OverheadCamera) {
        self.link = link
        self.camera = camera
    }

    public var body: some View {
        Color.black
            .ignoresSafeArea()
            .overlay {
                if let preview {
                    Image(uiImage: preview)
                        .resizable()
                        .scaledToFit()
                        .accessibilityLabel(Text("Overhead camera"))
                } else if let failure {
                    failureView(failure)
                } else {
                    ProgressView()
                }
            }
            .overlay(alignment: .top) {
                HStack(alignment: .center, spacing: Spacing.medium) {
                    GlassIconButton("Leave Overhead Camera", systemImage: "xmark") { dismiss() }
                    Spacer(minLength: 0)
                    OverheadConnectionChip(link: link)
                }
                .padding(Spacing.large)
            }
            .overlay(alignment: .bottom) {
                HUDPanel {
                    VStack(alignment: .leading, spacing: Spacing.xSmall) {
                        Text("Overhead Camera")
                            .font(.headline)
                        Text(statsText)
                            .font(.subheadline)
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .dynamicTypeSize(...DynamicTypeSize.xxLarge)
                .padding(Spacing.large)
            }
            .preferredColorScheme(.dark)
            .task { await send() }
    }

    private var statsText: String {
        guard link.state == .connected else {
            return String(localized: "Not sending: not connected to the racer")
        }
        let count = recentSends.count
        let kilobytes = count == 0 ? 0 : Double(recentSends.map(\.bytes).reduce(0, +)) / Double(count) / 1000
        return String(
            localized: "\(count) pictures/s · \(kilobytes, format: .number.precision(.fractionLength(0))) kB each",
        )
    }

    private func failureView(_ failure: OverheadCameraError) -> some View {
        ContentUnavailableView {
            Label("No Camera", systemImage: "video.slash")
        } description: {
            Text(failure.errorDescription ?? "")
        } actions: {
            if failure == .cameraDenied {
                Button("Open Settings") {
                    if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                }
            }
        }
    }

    private func send() async {
        var seq: UInt32 = 0
        do {
            for try await picture in camera.pictures() {
                preview = picture.preview
                let now = ContinuousClock.now
                recentSends.removeAll { now - $0.at > .seconds(1) }
                if link.sendOverhead(Frame(seq: seq, t: picture.takenAt, jpeg: picture.jpeg)) {
                    recentSends.append((now, picture.jpeg.count))
                }
                seq &+= 1
            }
        } catch let error as OverheadCameraError {
            failure = error
        } catch {
            failure = .cannotCapture
        }
    }
}

/// Whether the pictures reach the racer, at the link's state rate, so it reads the link in
/// its own view.
private struct OverheadConnectionChip: View {
    let link: RacerLink

    var body: some View {
        switch link.state {
        case .connected:
            StatusChip(link.hello?.name ?? String(localized: "Racer"), tone: .positive)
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

#Preview {
    OverheadCameraView(link: RacerLink(), camera: SimulatedOverheadCamera())
}
