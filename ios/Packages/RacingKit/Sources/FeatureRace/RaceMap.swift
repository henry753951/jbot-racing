import Foundation
import RacingDesign
import RacingLink
import RacingWire
import SwiftUI
import UIKit

/// `track`'s poster map: the picture `MapPose` coordinates refer to and the centreline in
/// driving order from the start line, both in picture pixels (x right, y down).
struct PosterMap {
    let picture: Image
    let size: CGSize
    let centreline: [CGPoint]
    let pixelsPerSide: Double
    /// Marker sides once round the closed centreline.
    let lapLength: Double

    /// The copies of `track/src/jbot_track/maps/poster.*` bundled with this module.
    @MainActor static let poster = PosterMap(named: "poster")

    private init(named name: String) {
        guard let pictureURL = Bundle.module.url(forResource: name, withExtension: "jpg"),
              let picture = UIImage(contentsOfFile: pictureURL.path),
              let fileURL = Bundle.module.url(forResource: name, withExtension: "json"),
              let data = try? Data(contentsOf: fileURL),
              let file = try? JSONDecoder().decode(File.self, from: data),
              file.centreline.allSatisfy({ $0.count == 2 }), file.centreline.count > 1
        else {
            preconditionFailure("the \(name) map is not bundled with FeatureRace")
        }
        self.picture = Image(uiImage: picture)
        size = picture.size
        centreline = file.centreline.map { CGPoint(x: $0[0], y: $0[1]) }
        pixelsPerSide = file.pixelsPerSide
        let loop = zip(centreline, centreline.dropFirst() + [centreline[0]])
        lapLength = loop.reduce(0) { $0 + hypot($1.1.x - $1.0.x, $1.1.y - $1.0.y) } / pixelsPerSide
    }

    /// How far round the lap `s` marker sides from the start line is, in [0, 1).
    func lapFraction(_ s: Double) -> Double {
        let remainder = s.truncatingRemainder(dividingBy: lapLength)
        return (remainder < 0 ? remainder + lapLength : remainder) / lapLength
    }

    private struct File: Decodable {
        let pixelsPerSide: Double
        let centreline: [[Double]]

        enum CodingKeys: String, CodingKey {
            case pixelsPerSide = "pixels_per_side"
            case centreline
        }
    }
}

/// How well the camera matches the map, from `MapPose.fit`.
enum MapMatch {
    case good
    case fair
    case poor

    init(fit: Double) {
        self = fit > 1.6 ? .good : fit >= 1.2 ? .fair : .poor
    }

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

/// Where the pilot of `runID` places the robot on the poster: the map with the recent trail
/// and the robot, and, while `isLive`, how far round the lap it is and how well it matches.
/// Reads the link's map pose itself so only this section follows every pose.
struct RaceMapSection: View {
    let link: RacerLink
    let runID: String
    let isLive: Bool
    /// The tallest the map may be, so it leaves room for the rest of the page.
    let maxHeight: CGFloat?

    var body: some View {
        let pose = link.mapPose.flatMap { $0.run == runID ? $0 : nil }
        if isLive || pose != nil {
            Section {
                RaceMap(pose: pose, trail: pose == nil ? [] : link.mapTrail, maxHeight: maxHeight)
                    .padding(.vertical, Spacing.xSmall)
                if isLive, let pose {
                    LapProgressRow(fraction: PosterMap.poster.lapFraction(pose.s))
                    LabeledContent("Map Match") {
                        MatchLabel(match: MapMatch(fit: pose.fit))
                    }
                }
            } header: {
                Text("Map")
            }
        }
    }
}

private struct RaceMap: View {
    let pose: MapPose?
    let trail: [MapPose]
    let maxHeight: CGFloat?
    private let map = PosterMap.poster

    var body: some View {
        let aspect = map.size.width / map.size.height
        GeometryReader { proxy in
            let scale = proxy.size.width / map.size.width
            ZStack(alignment: .topLeading) {
                map.picture
                    .resizable()
                    .saturation(0.6)
                    .opacity(pose == nil ? 0.35 : 1)
                Canvas { context, _ in
                    context.scaleBy(x: scale, y: scale)
                    drawCentreline(in: context, scale: scale)
                    drawTrail(in: context, scale: scale)
                }
                if let pose {
                    RobotMarker(pose: pose, scale: scale)
                }
            }
        }
        .aspectRatio(aspect, contentMode: .fit)
        .overlay {
            if pose == nil {
                Text("Position appears once the pilot is running")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(Spacing.medium)
            }
        }
        .clipShape(.rect(cornerRadius: Radius.inset, style: .continuous))
        .frame(maxWidth: maxHeight.map { $0 * aspect } ?? .infinity)
        .frame(maxWidth: .infinity)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text("Map"))
        .accessibilityValue(accessibilityValue)
    }

    private func drawCentreline(in context: GraphicsContext, scale: CGFloat) {
        var path = Path()
        path.addLines(map.centreline)
        path.closeSubpath()
        context.stroke(path, with: .color(.white.opacity(0.7)), style: StrokeStyle(lineWidth: 1.5 / scale, dash: [
            6 / scale,
            4 / scale,
        ]))
    }

    /// Each step coloured by the match where it ends; a jump longer than a marker side is a
    /// relocalization, not a drive, and is left out.
    private func drawTrail(in context: GraphicsContext, scale: CGFloat) {
        let style = StrokeStyle(lineWidth: 3 / scale, lineCap: .round)
        for (from, to) in zip(trail, trail.dropFirst()) {
            guard hypot(to.x - from.x, to.y - from.y) <= map.pixelsPerSide else { continue }
            var step = Path()
            step.move(to: CGPoint(x: from.x, y: from.y))
            step.addLine(to: CGPoint(x: to.x, y: to.y))
            context.stroke(step, with: .color(MapMatch(fit: to.fit).color), style: style)
        }
    }

    private var accessibilityValue: Text {
        guard let pose else { return Text("No position yet") }
        let progress = map.lapFraction(pose.s).formatted(.percent.precision(.fractionLength(0)))
        let match = MapMatch(fit: pose.fit).title.lowercased()
        return Text("Robot at \(progress) of the lap, \(match) match")
    }
}

/// The robot as a dot with an arrow along its heading, gliding between poses.
private struct RobotMarker: View {
    let pose: MapPose
    let scale: CGFloat
    /// Map pixels and radians; the heading is unwrapped so a turn through ±π animates the
    /// short way round.
    @State private var shown: (x: Double, y: Double, heading: Double)?
    @ScaledMetric(relativeTo: .body) private var dotSize: CGFloat = 14
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let shown = shown ?? (pose.x, pose.y, pose.heading)
        ZStack {
            HeadingArrow()
                .fill(.tint)
                .frame(width: dotSize * 0.7, height: dotSize * 0.8)
                .offset(x: dotSize * 0.95)
            Circle()
                .fill(.tint)
                .strokeBorder(.white, lineWidth: 2)
                .frame(width: dotSize, height: dotSize)
        }
        .frame(width: dotSize * 3, height: dotSize * 3)
        .rotationEffect(.radians(shown.heading))
        .shadow(color: .black.opacity(0.3), radius: 2)
        .position(x: shown.x * scale, y: shown.y * scale)
        .onChange(of: pose, initial: true) { _, pose in
            guard let current = self.shown else {
                self.shown = (pose.x, pose.y, pose.heading)
                return
            }
            let heading = current.heading + remainder(pose.heading - current.heading, 2 * .pi)
            withAnimation(reduceMotion ? nil : .linear(duration: 0.2)) {
                self.shown = (pose.x, pose.y, heading)
            }
        }
    }
}

/// A triangle pointing along +x.
private struct HeadingArrow: Shape {
    func path(in rect: CGRect) -> Path {
        Path { path in
            path.move(to: CGPoint(x: rect.maxX, y: rect.midY))
            path.addLine(to: CGPoint(x: rect.minX, y: rect.minY))
            path.addLine(to: CGPoint(x: rect.minX, y: rect.maxY))
            path.closeSubpath()
        }
    }
}

private struct LapProgressRow: View {
    let fraction: Double

    var body: some View {
        LabeledContent("Lap Progress") {
            HStack(spacing: Spacing.small) {
                ProgressView(value: fraction)
                    .frame(maxWidth: 120)
                    .accessibilityHidden(true)
                Text(fraction, format: .percent.precision(.fractionLength(0)))
                    .monospacedDigit()
            }
        }
    }
}

private struct MatchLabel: View {
    let match: MapMatch
    @ScaledMetric(relativeTo: .body) private var dotSize: CGFloat = 8

    var body: some View {
        HStack(spacing: Spacing.small) {
            Circle()
                .fill(match.color)
                .frame(width: dotSize, height: dotSize)
                .accessibilityHidden(true)
            Text(match.title)
        }
    }
}
