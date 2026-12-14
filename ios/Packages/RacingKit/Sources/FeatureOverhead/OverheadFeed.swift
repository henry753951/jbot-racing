import RacingDesign
import RacingLink
import SwiftUI
import UIKit

/// The racer's overhead pictures, as an overhead phone sends them: asks for them while
/// shown, decodes each off the main actor and shows the newest, or an empty state while
/// none has arrived for `staleAfter`.
public struct OverheadFeed: View {
    private let link: RacerLink
    private let maxHeight: CGFloat?
    @State private var picture: UIImage?
    /// Pictures shown so far, so each one restarts the wait for the next.
    @State private var received = 0

    private static let staleAfter = Duration.seconds(2)

    public init(link: RacerLink, maxHeight: CGFloat?) {
        self.link = link
        self.maxHeight = maxHeight
    }

    public var body: some View {
        Group {
            if let picture {
                Image(uiImage: picture)
                    .resizable()
                    .scaledToFit()
                    .frame(maxWidth: .infinity, maxHeight: maxHeight)
                    .clipShape(.rect(cornerRadius: Radius.inset, style: .continuous))
                    .accessibilityLabel(Text("Overhead camera"))
            } else {
                ContentUnavailableView(
                    "No Overhead Camera",
                    systemImage: "camera.metering.unknown",
                    description: Text("On a phone above the track, open Controls › Overhead Camera."),
                )
            }
        }
        .task {
            for await frame in link.overheadFrames() {
                if let image = await Self.decode(frame.jpeg) {
                    picture = image
                    received += 1
                }
            }
        }
        .task(id: received) {
            guard received > 0, await (try? Task.sleep(for: Self.staleAfter)) != nil else { return }
            picture = nil
        }
    }

    @concurrent
    private nonisolated static func decode(_ jpeg: Data) async -> UIImage? {
        UIImage(data: jpeg)?.preparingForDisplay()
    }
}
