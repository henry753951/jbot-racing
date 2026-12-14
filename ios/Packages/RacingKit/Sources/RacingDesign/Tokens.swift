import SwiftUI

public enum Spacing {
    public static let xSmall: CGFloat = 4
    public static let small: CGFloat = 8
    public static let medium: CGFloat = 12
    public static let large: CGFloat = 16
    public static let xLarge: CGFloat = 24
}

public enum Radius {
    /// Floating glass panels: HUD cards.
    public static let panel: CGFloat = 28
    /// Small surfaces nested inside a panel.
    public static let inset: CGFloat = 16
}

/// Animations for state changes. Each honours Reduce Motion, so pass the
/// environment's `accessibilityReduceMotion`.
public enum Motion {
    /// Panels and overlays entering or leaving.
    public static func panel(reduceMotion: Bool) -> Animation {
        reduceMotion ? .easeInOut(duration: 0.2) : .interpolatingSpring(duration: 0.45, bounce: 0)
    }

    /// Selection and other small in-place changes.
    public static func selection(reduceMotion: Bool) -> Animation {
        reduceMotion ? .easeInOut(duration: 0.15) : .snappy(duration: 0.3)
    }
}
