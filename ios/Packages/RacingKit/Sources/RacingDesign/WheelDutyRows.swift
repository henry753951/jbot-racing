import SwiftUI

/// The left and right wheel duty, each in [-1, 1], as bars growing left or right from the
/// centre with the signed value beside them.
public struct WheelDutyRows: View {
    private let left: Double
    private let right: Double

    public init(left: Double, right: Double) {
        self.left = left
        self.right = right
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: Spacing.small) {
            DutyRow(side: "L", duty: left)
                .accessibilityLabel(Text("Left wheel duty"))
            DutyRow(side: "R", duty: right)
                .accessibilityLabel(Text("Right wheel duty"))
        }
    }
}

private struct DutyRow: View {
    let side: String
    let duty: Double

    var body: some View {
        HStack(spacing: Spacing.small) {
            Text(verbatim: side)
                .font(.footnote.monospaced().weight(.semibold))
                .foregroundStyle(.secondary)
            DutyBar(duty: duty)
            Text(duty.formatted(.number.precision(.fractionLength(2)).sign(strategy: .always())))
                .font(.footnote.monospaced())
                .frame(minWidth: 44, alignment: .trailing)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityValue(Text(duty, format: .percent.precision(.fractionLength(0))))
    }
}

private struct DutyBar: View {
    let duty: Double

    var body: some View {
        Canvas { context, size in
            let track = Path(roundedRect: CGRect(origin: .zero, size: size), cornerRadius: size.height / 2)
            context.fill(track, with: .color(.primary.opacity(0.12)))
            let half = size.width / 2
            let length = half * CGFloat(min(abs(duty), 1))
            let bar = CGRect(x: duty < 0 ? half - length : half, y: 0, width: length, height: size.height)
            context.fill(Path(roundedRect: bar, cornerRadius: size.height / 2), with: .color(.primary.opacity(0.85)))
            context.fill(
                Path(CGRect(x: half - 0.5, y: 0, width: 1, height: size.height)),
                with: .color(.primary.opacity(0.4)),
            )
        }
        .frame(height: 6)
    }
}

#Preview {
    WheelDutyRows(left: 0.42, right: -0.18)
        .frame(width: 200)
        .padding(Spacing.xLarge)
}
