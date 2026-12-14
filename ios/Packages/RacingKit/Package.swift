// swift-tools-version: 6.2

import PackageDescription

let package = Package(
    name: "RacingKit",
    platforms: [.iOS(.v26)],
    products: [
        .library(name: "RacingWire", targets: ["RacingWire"]),
        .library(name: "RacingLink", targets: ["RacingLink"]),
        .library(name: "RacingMotion", targets: ["RacingMotion"]),
        .library(name: "RacingTracking", targets: ["RacingTracking"]),
        .library(name: "RacingDesign", targets: ["RacingDesign"]),
        .library(name: "FeatureDrive", targets: ["FeatureDrive"]),
        .library(name: "FeatureControlPanel", targets: ["FeatureControlPanel"]),
    ],
    targets: [
        .target(name: "RacingWire"),
        .target(name: "RacingLink", dependencies: ["RacingWire"]),
        .target(name: "RacingMotion", dependencies: ["RacingWire"]),
        .target(name: "RacingTracking", dependencies: ["RacingWire"]),
        .target(name: "RacingDesign"),

        .target(
            name: "FeatureDrive",
            dependencies: ["RacingDesign", "RacingLink", "RacingWire", "RacingMotion", "RacingTracking"],
        ),
        .target(
            name: "FeatureControlPanel",
            dependencies: ["RacingDesign", "RacingLink", "RacingWire", "RacingMotion", "RacingTracking"],
        ),

        .testTarget(name: "RacingWireTests", dependencies: ["RacingWire"]),
        .testTarget(name: "RacingLinkTests", dependencies: ["RacingLink", "RacingWire"]),
        .testTarget(name: "RacingMotionTests", dependencies: ["RacingMotion", "RacingWire"]),
        .testTarget(name: "RacingTrackingTests", dependencies: ["RacingTracking", "RacingWire"]),
    ],
)
