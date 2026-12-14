import SwiftUI

/// A one-axis thumb control over the camera: a clear-glass capsule and a glass knob that
/// follows the finger along it and springs back to the middle. Reports the deflection in
/// [-1, 1], up or right positive, and nil once the finger lifts or the system cancels the
/// touch. VoiceOver gets short nudges each way instead of a drag.
public struct GlassAxisPad: View {
    public enum Axis: Sendable {
        case vertical
        case horizontal
    }

    private let title: LocalizedStringKey
    private let axis: Axis
    private let onChange: (Double?) -> Void
    @GestureState private var knob: CGFloat?
    @ScaledMetric(relativeTo: .body) private var length: CGFloat = 184
    @ScaledMetric(relativeTo: .body) private var thickness: CGFloat = 72
    @Environment(\.isEnabled) private var isEnabled
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private static let nudge = Duration.milliseconds(400)

    public init(_ title: LocalizedStringKey, axis: Axis, onChange: @escaping (Double?) -> Void) {
        self.title = title
        self.axis = axis
        self.onChange = onChange
    }

    public var body: some View {
        let length = min(length, 240)
        let thickness = min(thickness, 88)
        let knobDiameter = thickness * 0.8
        let reach = (length - knobDiameter) / 2
        let size = axis == .vertical
            ? CGSize(width: thickness, height: length)
            : CGSize(width: length, height: thickness)
        GlassEffectContainer {
            ZStack {
                Capsule()
                    .fill(.clear)
                    .frame(width: size.width, height: size.height)
                    .glassEffect(.clear, in: .capsule)
                Image(systemName: axis == .vertical ? "arrow.up.and.down" : "arrow.left.and.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.secondary)
                    .frame(width: knobDiameter, height: knobDiameter)
                    .glassEffect(.regular.interactive(), in: .circle)
                    .offset(
                        x: axis == .horizontal ? knob ?? 0 : 0,
                        y: axis == .vertical ? knob ?? 0 : 0,
                    )
            }
        }
        .contentShape(.capsule)
        .gesture(
            DragGesture(minimumDistance: 0)
                .updating($knob) { drag, knob, transaction in
                    guard isEnabled else { return }
                    transaction.animation = nil
                    let offset = axis == .vertical
                        ? drag.location.y - size.height / 2
                        : drag.location.x - size.width / 2
                    knob = min(max(offset, -reach), reach)
                },
        )
        .animation(Motion.selection(reduceMotion: reduceMotion), value: knob == nil)
        .onChange(of: knob) { _, knob in
            // Screen y grows downwards; up is forward.
            onChange(knob.map { Double(axis == .vertical ? -$0 / reach : $0 / reach) })
        }
        .sensoryFeedback(.impact(weight: .light), trigger: knob == nil)
        .opacity(isEnabled ? 1 : 0.5)
        .accessibilityElement()
        .accessibilityLabel(Text(title))
        .accessibilityHint(Text("Drag to drive. Let go to stop."))
        .accessibilityAction(named: Text(axis == .vertical ? "Forward" : "Turn Right")) { nudge(0.5) }
        .accessibilityAction(named: Text(axis == .vertical ? "Back" : "Turn Left")) { nudge(-0.5) }
    }

    private func nudge(_ deflection: Double) {
        guard isEnabled else { return }
        onChange(deflection)
        Task {
            try? await Task.sleep(for: Self.nudge)
            onChange(nil)
        }
    }
}

#Preview {
    HStack(spacing: Spacing.xLarge) {
        GlassAxisPad("Throttle", axis: .vertical) { _ in }
        GlassAxisPad("Steering", axis: .horizontal) { _ in }
    }
    .padding(Spacing.xLarge)
    .background(.indigo.gradient)
    .preferredColorScheme(.dark)
}
