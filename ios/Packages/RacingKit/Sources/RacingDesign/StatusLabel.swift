import SwiftUI

public enum StatusTone: Sendable {
    case neutral
    case pending
    case positive
    case negative

    public var color: Color {
        switch self {
        case .neutral: .secondary
        case .pending: .orange
        case .positive: .green
        case .negative: .red
        }
    }
}

/// A status line with a coloured dot, e.g. the racer connection state. Built
/// from plain text rather than `Label` so it sits inline in `LabeledContent`
/// and list rows instead of taking the row's icon layout.
public struct StatusLabel: View {
    private let title: String
    private let tone: StatusTone
    @ScaledMetric(relativeTo: .body) private var dotSize: CGFloat = 8

    public init(_ title: String, tone: StatusTone) {
        self.title = title
        self.tone = tone
    }

    public var body: some View {
        HStack(spacing: Spacing.small) {
            Circle()
                .fill(tone.color)
                .frame(width: dotSize, height: dotSize)
                .accessibilityHidden(true)
            Text(title)
                .contentTransition(.opacity)
        }
        .accessibilityElement(children: .combine)
    }
}

#Preview {
    Form {
        LabeledContent("Status") {
            StatusLabel("Connected", tone: .positive)
        }
        StatusLabel("Connecting…", tone: .pending)
        StatusLabel("Disconnected", tone: .neutral)
        StatusLabel("Unreachable", tone: .negative)
    }
}
