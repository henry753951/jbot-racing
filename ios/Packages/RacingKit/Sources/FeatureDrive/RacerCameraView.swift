import RacingLink
import SwiftUI
import UIKit

/// The robot's camera, filling its frame. Asks the racer for video only while the app is
/// active, decodes each JPEG off the main actor and shows the newest one; frames that
/// arrive during a decode are skipped.
struct RacerCameraView: View {
    let link: RacerLink
    @State private var picture: UIImage?
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        Color.clear
            .background { CameraBackdrop() }
            .overlay {
                if let picture {
                    Image(uiImage: picture)
                        .resizable()
                        .scaledToFill()
                }
            }
            .clipped()
            .accessibilityElement()
            .accessibilityLabel(Text("Robot camera"))
            .accessibilityValue(picture == nil ? Text("No picture") : Text("Live"))
            .accessibilityAddTraits(.isImage)
            .task(id: scenePhase == .active) {
                guard scenePhase == .active else { return }
                for await frame in link.frames() {
                    if let image = await Self.decode(frame.jpeg) {
                        picture = image
                    }
                }
            }
            .onChange(of: link.state == .connected) { _, isConnected in
                if !isConnected { picture = nil }
            }
    }

    @concurrent
    private nonisolated static func decode(_ jpeg: Data) async -> UIImage? {
        UIImage(data: jpeg)?.preparingForDisplay()
    }
}
