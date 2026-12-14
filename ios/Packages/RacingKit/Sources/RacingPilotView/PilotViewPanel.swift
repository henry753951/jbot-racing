import RacingDesign
import RacingWire
import SwiftUI

/// What the onboard pilot sees: the ground ahead from above with the candidate arcs it
/// weighed, the one it chose, and how it is driving. Lays the picture and the readouts side by
/// side where height is compact. `view` nil shows the empty picture and `placeholder`;
/// `sightMaxHeight` is the tallest the picture may be, so the panel leaves room around it.
public struct PilotViewPanel: View {
    private let view: PilotView?
    private let placeholder: LocalizedStringKey
    private let sightMaxHeight: CGFloat?
    @Environment(\.verticalSizeClass) private var verticalSizeClass

    public init(
        _ view: PilotView?,
        placeholder: LocalizedStringKey = "Waiting for the pilot’s view…",
        sightMaxHeight: CGFloat? = nil,
    ) {
        self.view = view
        self.placeholder = placeholder
        self.sightMaxHeight = sightMaxHeight
    }

    public var body: some View {
        let layout = verticalSizeClass == .compact
            ? AnyLayout(HStackLayout(alignment: .center, spacing: Spacing.medium))
            : AnyLayout(VStackLayout(alignment: .leading, spacing: Spacing.medium))
        layout {
            PilotSight(view: view, placeholder: placeholder, maxHeight: sightMaxHeight)
                .frame(maxWidth: verticalSizeClass == .compact ? nil : .infinity)
            PilotReadouts(view: view)
                .frame(maxWidth: verticalSizeClass == .compact ? 200 : .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text("Pilot View"))
        .accessibilityValue(accessibilityValue)
    }

    private var accessibilityValue: Text {
        guard let view else { return Text(placeholder) }
        let left = view.left.formatted(.number.precision(.fractionLength(2)))
        let right = view.right.formatted(.number.precision(.fractionLength(2)))
        let summary = String(
            localized: "\(steeringTitle(view.curvature)), \(MatchGrade(score: view.quality).title) match, left \(left) right \(right)",
        )
        return Text(view.startLine ? String(localized: "\(summary), start line ahead") : summary)
    }
}

public extension MatchGrade {
    var color: Color {
        switch self {
        case .good: .blue
        case .fair: .orange
        case .poor: .gray
        }
    }

    var title: String {
        switch self {
        case .good: String(localized: "Good")
        case .fair: String(localized: "Fair")
        case .poor: String(localized: "Poor")
        }
    }
}

/// Curvature below this, 1 / marker side, reads as straight.
private let straightCurvature = 0.005

/// Curvature in 1 / marker side, positive right, as a spoken phrase.
private func steeringTitle(_ curvature: Double) -> String {
    let amount = abs(curvature).formatted(.number.precision(.fractionLength(2)))
    if curvature >= straightCurvature { return String(localized: "Steering \(amount) right") }
    if curvature <= -straightCurvature { return String(localized: "Steering \(amount) left") }
    return String(localized: "Straight ahead")
}

private struct PilotReadouts: View {
    let view: PilotView?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.small) {
            Grid(alignment: .leading, horizontalSpacing: Spacing.medium, verticalSpacing: Spacing.xSmall) {
                GridRow {
                    Text("Steering").foregroundStyle(.secondary)
                    Text(view.map { steeringValue($0.curvature) } ?? "–")
                }
                GridRow {
                    Text("Match").foregroundStyle(.secondary)
                    if let view {
                        MatchValue(quality: view.quality)
                    } else {
                        Text(verbatim: "–")
                    }
                }
                GridRow {
                    Text("Dashes").foregroundStyle(.secondary)
                    Text(view.map { $0.dash.formatted(.percent.precision(.fractionLength(0))) } ?? "–")
                }
            }
            .font(.subheadline)
            .monospacedDigit()
            WheelDutyRows(left: view?.left ?? 0, right: view?.right ?? 0)
        }
        .opacity(view == nil ? 0.5 : 1)
    }

    private func steeringValue(_ curvature: Double) -> String {
        let amount = abs(curvature).formatted(.number.precision(.fractionLength(2)))
        if curvature >= straightCurvature { return String(localized: "\(amount) right") }
        if curvature <= -straightCurvature { return String(localized: "\(amount) left") }
        return String(localized: "Straight")
    }
}

private struct MatchValue: View {
    let quality: Double
    @ScaledMetric(relativeTo: .subheadline) private var dotSize: CGFloat = 8

    var body: some View {
        let grade = MatchGrade(score: quality)
        HStack(spacing: Spacing.xSmall) {
            Circle()
                .fill(grade.color)
                .frame(width: dotSize, height: dotSize)
            Text(grade.title)
            Text(quality, format: .number.precision(.fractionLength(2)))
                .foregroundStyle(.secondary)
        }
    }
}

/// The ground ahead from above with the robot at the bottom centre, x right and z up the
/// screen, at one scale for both axes.
private struct PilotSight: View {
    let view: PilotView?
    let placeholder: LocalizedStringKey
    let maxHeight: CGFloat?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let frame = SightFrame(view)
        Canvas { context, size in
            drawUnseen(in: context, size: size)
            if let view {
                drawCells(of: view, in: context, frame: frame, size: size)
                drawCandidates(of: view, in: context, frame: frame, size: size)
            }
            drawRobot(in: context, at: frame.point(x: 0, z: 0, in: size))
        }
        .overlay {
            if let view {
                ChosenArc(curvature: view.curvature, look: view.look, frame: frame)
                    .stroke(.white.opacity(0.9), style: StrokeStyle(lineWidth: 5, lineCap: .round))
                    .overlay {
                        ChosenArc(curvature: view.curvature, look: view.look, frame: frame)
                            .stroke(.tint, style: StrokeStyle(lineWidth: 2.5, lineCap: .round))
                    }
                    .animation(reduceMotion ? nil : .linear(duration: 0.2), value: view.curvature)
            } else {
                Text(placeholder)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(Spacing.medium)
            }
        }
        .overlay(alignment: .topTrailing) {
            if view?.startLine == true {
                Label("Start Line", systemImage: "flag.checkered")
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, Spacing.small)
                    .padding(.vertical, Spacing.xSmall)
                    .background(.regularMaterial, in: .capsule)
                    .padding(Spacing.small)
                    .transition(.opacity)
            }
        }
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.2), value: view?.startLine)
        .aspectRatio(frame.aspect, contentMode: .fit)
        .clipShape(.rect(cornerRadius: Radius.inset, style: .continuous))
        .frame(maxWidth: maxHeight.map { $0 * frame.aspect } ?? .infinity)
    }

    /// Hatched, for ground the camera does not see; cells paint over it.
    private func drawUnseen(in context: GraphicsContext, size: CGSize) {
        context.fill(Path(CGRect(origin: .zero, size: size)), with: .color(.secondary.opacity(0.12)))
        var hatch = Path()
        let step: CGFloat = 8
        var offset = -size.height
        while offset < size.width {
            hatch.move(to: CGPoint(x: offset, y: size.height))
            hatch.addLine(to: CGPoint(x: offset + size.height, y: 0))
            offset += step
        }
        context.stroke(hatch, with: .color(.secondary.opacity(0.18)), lineWidth: 1)
    }

    /// Each kind of cell as one path of row runs, so the grid fills in three calls.
    private func drawCells(of view: PilotView, in context: GraphicsContext, frame: SightFrame, size: CGSize) {
        let cellWidth = (view.xMax - view.xMin) / Double(view.cellsWide)
        let cellDepth = (view.zMax - view.zMin) / Double(view.cellsDeep)
        var paths: [PilotView.Cell: Path] = [:]
        for row in 0 ..< view.cellsDeep {
            let far = frame.point(x: 0, z: view.zMax - Double(row) * cellDepth, in: size).y
            let near = frame.point(x: 0, z: view.zMax - Double(row + 1) * cellDepth, in: size).y
            var column = 0
            while column < view.cellsWide {
                let cell = view.cells[row * view.cellsWide + column]
                var end = column + 1
                while end < view.cellsWide, view.cells[row * view.cellsWide + end] == cell {
                    end += 1
                }
                if cell != .unseen {
                    let left = frame.point(x: view.xMin + Double(column) * cellWidth, z: 0, in: size).x
                    let right = frame.point(x: view.xMin + Double(end) * cellWidth, z: 0, in: size).x
                    paths[cell, default: Path()].addRect(CGRect(
                        x: left,
                        y: far,
                        width: right - left,
                        height: near - far,
                    ))
                }
                column = end
            }
        }
        let colors: [(PilotView.Cell, Color)] = [
            (.road, Color(white: 0.9)),
            (.edge, .green),
            (.dark, Color(white: 0.2)),
        ]
        for (cell, color) in colors {
            if let path = paths[cell] {
                context.fill(path, with: .color(color))
            }
        }
    }

    /// Every candidate arc, dim to bright and thin to thick by its score within this view.
    private func drawCandidates(of view: PilotView, in context: GraphicsContext, frame: SightFrame, size: CGSize) {
        guard let low = view.scores.min(), let high = view.scores.max() else { return }
        let range = high - low
        for (curvature, score) in zip(PilotView.candidateCurvatures, view.scores) {
            let strength = range > 1e-9 ? (score - low) / range : 0.5
            var arc = Path()
            arc
                .addLines(
                    arcPoints(curvature: curvature, look: view.look)
                        .map { frame.point(x: $0.x, z: $0.z, in: size) },
                )
            context.stroke(
                arc,
                with: .color(.accentColor.opacity(0.06 + 0.6 * strength * strength)),
                lineWidth: 0.75 + strength,
            )
        }
    }

    private func drawRobot(in context: GraphicsContext, at point: CGPoint) {
        let width: CGFloat = 12
        var chevron = Path()
        chevron.move(to: CGPoint(x: point.x, y: point.y - width))
        chevron.addLine(to: CGPoint(x: point.x + width * 0.7, y: point.y + width * 0.4))
        chevron.addLine(to: CGPoint(x: point.x, y: point.y))
        chevron.addLine(to: CGPoint(x: point.x - width * 0.7, y: point.y + width * 0.4))
        chevron.closeSubpath()
        context.fill(chevron, with: .style(.tint))
        context.stroke(chevron, with: .color(.white), lineWidth: 1.5)
    }
}

/// The part of the robot frame the sight shows: the grid, widened to be symmetric about the
/// robot and to reach down to it, with a margin below for the robot itself. Marker sides.
private struct SightFrame: Equatable {
    let halfWidth: Double
    let near: Double
    let far: Double

    init(_ view: PilotView?) {
        guard let view else {
            self.init(halfWidth: 1, near: -0.15, far: 2)
            return
        }
        let far = max(view.zMax, 0.1)
        let start = min(view.zMin, 0)
        self.init(
            halfWidth: max(abs(view.xMin), abs(view.xMax), 0.1),
            near: start - (far - start) * 0.08,
            far: far,
        )
    }

    private init(halfWidth: Double, near: Double, far: Double) {
        self.halfWidth = halfWidth
        self.near = near
        self.far = far
    }

    var aspect: CGFloat {
        2 * halfWidth / (far - near)
    }

    func point(x: Double, z: Double, in size: CGSize) -> CGPoint {
        CGPoint(
            x: (x + halfWidth) / (2 * halfWidth) * size.width,
            y: (far - z) / (far - near) * size.height,
        )
    }
}

/// Points along the arc of `curvature` (1 / marker side, positive right) from the robot,
/// heading +z, `look` marker sides long.
private func arcPoints(curvature: Double, look: Double) -> [(x: Double, z: Double)] {
    let steps = 24
    return (0 ... steps).map { step in
        let s = look * Double(step) / Double(steps)
        guard abs(curvature) > 1e-6 else { return (0, s) }
        return ((1 - cos(curvature * s)) / curvature, sin(curvature * s) / curvature)
    }
}

/// The chosen arc, animatable in its curvature so it glides between views.
private struct ChosenArc: Shape {
    var curvature: Double
    let look: Double
    let frame: SightFrame

    var animatableData: Double {
        get { curvature }
        set { curvature = newValue }
    }

    func path(in rect: CGRect) -> Path {
        var path = Path()
        path.addLines(arcPoints(curvature: curvature, look: look).map { frame.point(x: $0.x, z: $0.z, in: rect.size) })
        return path
    }
}

#Preview {
    let cells = (0 ..< 24).flatMap { row -> [PilotView.Cell] in
        (0 ..< 32).map { column in
            let x = Double(column) - 15.5 - Double(row) * 0.4
            if row > 18, abs(x) > 10 { return .unseen }
            if abs(x) > 12 { return .edge }
            if abs(x) < 0.6, row % 4 < 2 { return .dark }
            return .road
        }
    }
    let scores = PilotView.candidateCurvatures.map { exp(-pow(($0 - 0.4) / 0.6, 2)) * 1.8 }
    List {
        PilotViewPanel(PilotView(
            run: "r1", curvature: 0.4, quality: 1.8, dash: 0.7, startLine: true, left: 0.18, right: 0.12, look: 1.6,
            scores: scores, cells: cells, cellsWide: 32, cellsDeep: 24, xMin: -1.2, xMax: 1.2, zMin: 0.3,
            zMax: 2.1,
        ))
        PilotViewPanel(nil)
    }
}
