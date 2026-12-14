import RacingDesign
import RacingLink
import RacingWire
import SwiftUI

/// The throttle curve from no push to a full push, against the straight line, with a dot
/// on it for a push the person drags along the plot to try.
struct ThrottleCurvePlot: View {
    let expo: Double
    @State private var push = 0.5
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ScaledMetric(relativeTo: .body) private var height: CGFloat = 110
    @ScaledMetric(relativeTo: .body) private var dotSize: CGFloat = 10

    var body: some View {
        let throttle = Drive.throttleCurve(push, expo: expo)
        VStack(alignment: .leading, spacing: Spacing.xSmall) {
            GeometryReader { geometry in
                let size = geometry.size
                ZStack(alignment: .topLeading) {
                    RoundedRectangle(cornerRadius: Radius.inset / 2, style: .continuous)
                        .fill(.quaternary.opacity(0.5))
                    CurveShape(expo: 0)
                        .stroke(.secondary.opacity(0.5), style: StrokeStyle(lineWidth: 1, dash: [4, 4]))
                    CurveShape(expo: expo)
                        .stroke(.tint, style: StrokeStyle(lineWidth: 2.5, lineCap: .round))
                    Circle()
                        .fill(.tint)
                        .stroke(.background, lineWidth: 2)
                        .frame(width: dotSize, height: dotSize)
                        .position(x: push * size.width, y: (1 - throttle) * size.height)
                }
                .contentShape(.rect)
                .gesture(DragGesture(minimumDistance: 0).onChanged { drag in
                    push = min(max(drag.location.x / size.width, 0), 1)
                })
            }
            .frame(height: height)
            .animation(Motion.selection(reduceMotion: reduceMotion), value: expo)
            HStack {
                Text("Push \(push, format: .percent.precision(.fractionLength(0)))")
                Spacer()
                Text("Throttle \(throttle, format: .percent.precision(.fractionLength(0)))")
            }
            .font(.caption.monospacedDigit())
            .foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text("Throttle curve"))
        .accessibilityValue(Text(
            "A \(push, format: .percent.precision(.fractionLength(0))) push gives \(throttle, format: .percent.precision(.fractionLength(0))) throttle",
        ))
        .accessibilityAdjustableAction { direction in
            switch direction {
            case .increment: push = min(push + 0.1, 1)
            case .decrement: push = max(push - 0.1, 0)
            @unknown default: break
            }
        }
    }
}

/// `Drive.throttleCurve` for pushes from 0 to 1, left to right, bottom to top.
private struct CurveShape: Shape {
    var expo: Double

    var animatableData: Double {
        get { expo }
        set { expo = newValue }
    }

    func path(in rect: CGRect) -> Path {
        Path { path in
            let steps = 48
            for step in 0 ... steps {
                let push = Double(step) / Double(steps)
                let point = CGPoint(
                    x: rect.minX + push * rect.width,
                    y: rect.maxY - Drive.throttleCurve(push, expo: expo) * rect.height,
                )
                if step == 0 { path.move(to: point) } else { path.addLine(to: point) }
            }
        }
    }
}

#Preview {
    Form {
        ThrottleCurvePlot(expo: 0.6)
    }
}
