import SwiftUI

/// A thumb stick over the camera: a clear-glass base and a glass knob that follows the
/// finger within it. Reports the deflection with x to the right and y up, inside the unit
/// circle, and nil once the finger lifts or the system cancels the touch. VoiceOver gets
/// short nudges in each direction instead of a drag.
public struct GlassJoystick: View {
    private let title: LocalizedStringKey
    private let onChange: (SIMD2<Double>?) -> Void
    @GestureState private var knob: CGSize?
    @ScaledMetric(relativeTo: .body) private var diameter: CGFloat = 156
    @Environment(\.isEnabled) private var isEnabled
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private static let nudge = Duration.milliseconds(400)

    public init(_ title: LocalizedStringKey, onChange: @escaping (SIMD2<Double>?) -> Void) {
        self.title = title
        self.onChange = onChange
    }

    public var body: some View {
        let diameter = min(diameter, 200)
        let knobDiameter = diameter * 0.42
        let reach = (diameter - knobDiameter) / 2
        GlassEffectContainer {
            ZStack {
                Circle()
                    .fill(.clear)
                    .frame(width: diameter, height: diameter)
                    .glassEffect(.clear, in: .circle)
                Image(systemName: "arrow.up.and.down.and.arrow.left.and.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.secondary)
                    .frame(width: knobDiameter, height: knobDiameter)
                    .glassEffect(.regular.interactive(), in: .circle)
                    .offset(knob ?? .zero)
            }
        }
        .contentShape(.circle)
        .gesture(
            DragGesture(minimumDistance: 0)
                .updating($knob) { drag, knob, transaction in
                    guard isEnabled else { return }
                    transaction.animation = nil
                    let offset = CGSize(width: drag.location.x - diameter / 2, height: drag.location.y - diameter / 2)
                    let length = max(hypot(offset.width, offset.height), 1)
                    let scale = min(1, reach / length)
                    knob = CGSize(width: offset.width * scale, height: offset.height * scale)
                },
        )
        .animation(Motion.selection(reduceMotion: reduceMotion), value: knob == nil)
        .onChange(of: knob) { _, knob in
            onChange(knob.map { SIMD2(Double($0.width / reach), Double(-$0.height / reach)) })
        }
        .sensoryFeedback(.impact(weight: .light), trigger: knob == nil)
        .opacity(isEnabled ? 1 : 0.5)
        .accessibilityElement()
        .accessibilityLabel(Text(title))
        .accessibilityHint(Text("Drag to drive. Let go to stop."))
        .accessibilityAction(named: Text("Forward")) { nudge(SIMD2(0, 0.5)) }
        .accessibilityAction(named: Text("Back")) { nudge(SIMD2(0, -0.5)) }
        .accessibilityAction(named: Text("Turn Left")) { nudge(SIMD2(-0.5, 0)) }
        .accessibilityAction(named: Text("Turn Right")) { nudge(SIMD2(0.5, 0)) }
    }

    private func nudge(_ deflection: SIMD2<Double>) {
        guard isEnabled else { return }
        onChange(deflection)
        Task {
            try? await Task.sleep(for: Self.nudge)
            onChange(nil)
        }
    }
}

#Preview {
    GlassJoystick("Drive") { _ in }
        .padding(Spacing.xLarge)
        .background(.indigo.gradient)
        .preferredColorScheme(.dark)
}
