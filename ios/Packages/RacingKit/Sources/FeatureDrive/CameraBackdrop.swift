import SwiftUI

/// Stands in for the robot camera until its first frame: a soft,
/// out-of-focus room tone so the glass has something to refract.
struct CameraBackdrop: View {
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        MeshGradient(
            width: 3,
            height: 3,
            points: [
                [0, 0], [0.5, 0], [1, 0],
                [0, 0.45], [0.62, 0.52], [1, 0.4],
                [0, 1], [0.45, 1], [1, 1],
            ],
            colors: colorScheme == .dark ? [
                Color(white: 0.20), Color(white: 0.16), Color(red: 0.13, green: 0.14, blue: 0.17),
                Color(red: 0.17, green: 0.15, blue: 0.13), Color(white: 0.24), Color(white: 0.12),
                Color(white: 0.06), Color(red: 0.08, green: 0.08, blue: 0.10), Color(white: 0.04),
            ] : [
                Color(white: 0.94), Color(white: 0.88), Color(red: 0.84, green: 0.87, blue: 0.91),
                Color(red: 0.91, green: 0.87, blue: 0.82), Color(white: 0.97), Color(white: 0.80),
                Color(white: 0.66), Color(red: 0.70, green: 0.68, blue: 0.65), Color(white: 0.58),
            ],
        )
        .accessibilityHidden(true)
    }
}
