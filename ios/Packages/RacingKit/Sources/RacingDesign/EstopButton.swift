import SwiftUI

/// The emergency stop. Engaging takes one tap and acts at once; while latched the button
/// says so, and releasing takes a confirmation. Disable it while the robot cannot be
/// reached.
public struct EstopButton: View {
    private let isLatched: Bool
    private let engage: () -> Void
    private let release: () -> Void
    @State private var isConfirming = false
    @State private var engageTaps = 0
    @Environment(\.verticalSizeClass) private var verticalSizeClass

    public init(isLatched: Bool, engage: @escaping () -> Void, release: @escaping () -> Void) {
        self.isLatched = isLatched
        self.engage = engage
        self.release = release
    }

    public var body: some View {
        Button {
            if isLatched {
                isConfirming = true
            } else {
                engageTaps += 1
                engage()
            }
        } label: {
            Label {
                VStack(alignment: .leading, spacing: 0) {
                    Text(isLatched ? "Stopped" : "Emergency Stop")
                        .font(.system(.headline, design: .rounded, weight: .bold))
                    if isLatched {
                        Text("Tap to release")
                            .font(.caption.weight(.medium))
                            .foregroundStyle(.secondary)
                    }
                }
            } icon: {
                Image(systemName: "exclamationmark.octagon.fill")
                    .font(.title3.weight(.bold))
                    .foregroundStyle(isLatched ? AnyShapeStyle(.red) : AnyShapeStyle(.white))
            }
            .lineLimit(1)
            .minimumScaleFactor(0.7)
            .padding(.horizontal, Spacing.large)
            .frame(maxWidth: .infinity, minHeight: verticalSizeClass == .compact ? 48 : 56)
        }
        .buttonStyle(EstopButtonStyle(isLatched: isLatched))
        .accessibilityLabel(Text(isLatched ? "Emergency stop on" : "Emergency Stop"))
        .accessibilityHint(Text(isLatched ? "Asks before releasing it." : "Stops the robot’s motors immediately."))
        .confirmationDialog("Release the emergency stop?", isPresented: $isConfirming, titleVisibility: .visible) {
            Button("Release", role: .destructive, action: release)
        } message: {
            Text("The robot can move again.")
        }
        // Pinned in place, so it must fit at any text size; the large content viewer shows the capped text.
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
        .accessibilityShowsLargeContentViewer()
        .sensoryFeedback(.impact(weight: .heavy, intensity: 1), trigger: engageTaps)
        .sensoryFeedback(.success, trigger: isLatched) { old, new in old && !new }
    }
}

private struct EstopButtonStyle: ButtonStyle {
    let isLatched: Bool
    @Environment(\.isEnabled) private var isEnabled
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeBody(configuration: Configuration) -> some View {
        let shape = RoundedRectangle(cornerRadius: Radius.inset, style: .continuous)
        configuration.label
            .foregroundStyle(isLatched ? AnyShapeStyle(.primary) : AnyShapeStyle(.white))
            .background {
                if isLatched {
                    shape.fill(.regularMaterial)
                    shape.strokeBorder(.red, lineWidth: 2)
                } else {
                    shape.fill(Color.red.gradient).brightness(-0.1)
                }
            }
            .contentShape(shape)
            .brightness(configuration.isPressed ? -0.1 : 0)
            .opacity(isEnabled ? 1 : 0.55)
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.985 : 1)
            .animation(Motion.selection(reduceMotion: reduceMotion), value: configuration.isPressed)
    }
}

#Preview {
    VStack(spacing: Spacing.large) {
        EstopButton(isLatched: false) {} release: {}
        EstopButton(isLatched: true) {} release: {}
        EstopButton(isLatched: false) {} release: {}
            .disabled(true)
    }
    .frame(width: 220)
    .padding(Spacing.xLarge)
    .background(.teal.gradient)
}
