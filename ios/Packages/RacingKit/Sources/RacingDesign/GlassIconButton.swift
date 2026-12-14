import SwiftUI

/// Circular clear-glass button showing only an SF Symbol, for controls floating
/// over the camera. `title` is the accessibility label and the label
/// shown by large content viewer.
public struct GlassIconButton: View {
    private let title: LocalizedStringKey
    private let systemImage: String
    private let action: () -> Void

    public init(_ title: LocalizedStringKey, systemImage: String, action: @escaping () -> Void) {
        self.title = title
        self.systemImage = systemImage
        self.action = action
    }

    public var body: some View {
        Button(action: action) {
            Label(title, systemImage: systemImage)
                .labelStyle(.iconOnly)
                .font(.title3.weight(.medium))
        }
        .buttonStyle(.glass(.clear))
        .buttonBorderShape(.circle)
        .controlSize(.large)
    }
}

#Preview {
    HStack(spacing: Spacing.large) {
        GlassIconButton("Controls", systemImage: "slider.horizontal.3") {}
    }
    .padding(Spacing.xLarge)
    .background(.indigo.gradient)
    .preferredColorScheme(.dark)
}
