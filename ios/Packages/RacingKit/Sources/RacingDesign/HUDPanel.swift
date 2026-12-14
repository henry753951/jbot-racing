import SwiftUI

/// Floating Liquid Glass container for content laid over the camera.
/// `isInteractive` makes the glass react to touches, for a panel that is
/// tappable as a whole but holds its own controls, so it cannot be a button.
public struct HUDPanel<Content: View>: View {
    private let padding: CGFloat
    private let isInteractive: Bool
    private let content: Content

    public init(padding: CGFloat = Spacing.large, isInteractive: Bool = false, @ViewBuilder content: () -> Content) {
        self.padding = padding
        self.isInteractive = isInteractive
        self.content = content()
    }

    public var body: some View {
        content
            .padding(padding)
            .glassEffect(
                isInteractive ? .regular.interactive() : .regular,
                in: .rect(cornerRadius: Radius.panel, style: .continuous),
            )
    }
}

#Preview {
    HUDPanel {
        Label("Recording", systemImage: "record.circle")
    }
    .padding(Spacing.xLarge)
    .background(.teal.gradient)
    .preferredColorScheme(.dark)
}
