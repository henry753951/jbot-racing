import Foundation
import RacingWire
import Testing

/// The JSON object `text` encodes, for comparing fields regardless of key order.
private func object(_ text: String) throws -> NSDictionary {
    try #require(try JSONSerialization.jsonObject(with: Data(text.utf8)) as? NSDictionary)
}

private var stateObject: [String: Any] {
    [
        "type": "state", "t": 1_765_000_000.25, "left": 0.2, "right": -0.1, "estopped": false, "max_duty": 0.3,
        "recording": NSNull(), "recorded_frames": 0, "camera_fps": 29.5,
    ]
}

private var runStatusObject: [String: Any] {
    [
        "type": "run_status", "run": "r1", "preset": "follow-h15", "phase": "running", "message": "", "laps": 2,
        "lap": 1, "losses": 0, "elapsed_s": 21.5, "last_lap_s": 19.2, "best_lap_s": 19.2, "start_line": false,
        "curvature": -0.8, "quality": 0.9,
    ]
}

private var mapPoseObject: [String: Any] {
    ["type": "map_pose", "run": "r1", "x": 412.5, "y": 230.25, "heading": -1.5, "s": 12.75, "fit": 1.8]
}

private let pilotScores = (0 ..< 61).map { Double($0) / 20 }

private var pilotViewObject: [String: Any] {
    [
        "type": "pilot_view", "run": "r1", "curvature": 0.4, "quality": 1.7, "dash": 0.8, "start_line": true,
        "left": 0.18, "right": 0.12, "look": 1.5,
        "scores": pilotScores.map { "\($0)" }.joined(separator: ","),
        "cells": " g.dg.. ", "cells_wide": 4, "cells_deep": 2,
        "x_min": -1, "x_max": 1, "z_min": 0.2, "z_max": 1.8,
    ]
}

private var wheelCalibrationObject: [String: Any] {
    [
        "type": "wheel_calibration", "run": "r1", "left_deadband": 0.11, "right_deadband": 0.13, "forward": 2.5,
        "turn": 6.25, "t": 1_765_700_000.5,
    ]
}

private func pilotView(with changes: [String: Any]) throws -> String {
    try text(pilotViewObject.merging(changes) { $1 })
}

private func runStatus(with changes: [String: Any]) throws -> String {
    try text(runStatusObject.merging(changes) { $1 })
}

private func text(_ object: [String: Any]) throws -> String {
    try String(decoding: JSONSerialization.data(withJSONObject: object), as: UTF8.self)
}

private func state(with changes: [String: Any]) throws -> String {
    try text(stateObject.merging(changes) { $1 })
}

struct ClientEncodingTests {
    @Test func `writes each message with exactly the fields the racer expects`() throws {
        let cases: [(ClientMessage, NSDictionary)] = [
            (.drive(Drive(left: 0.5, right: -0.25)), ["type": "drive", "left": 0.5, "right": -0.25]),
            (
                .manualDrive(Drive(left: 0.5, right: -0.25)),
                ["type": "manual_drive", "left": 0.5, "right": -0.25],
            ),
            (.estop(Estop(engaged: true)), ["type": "estop", "engaged": true]),
            (.setMaxDuty(SetMaxDuty(maxDuty: 0.4)), ["type": "set_max_duty", "max_duty": 0.4]),
            (.record(RecordMessage(on: true, label: "lap_1")), ["type": "record", "on": true, "label": "lap_1"]),
            (.video(Video(on: false)), ["type": "video", "on": false]),
            (.overhead(Overhead(on: true)), ["type": "overhead", "on": true]),
        ]
        for (message, expected) in cases {
            #expect(try object(message.encoded()) == expected)
        }
    }

    @Test func `writes booleans as JSON booleans, not numbers`() throws {
        #expect(try ClientMessage.estop(Estop(engaged: true)).encoded() == #"{"engaged":true,"type":"estop"}"#)
    }

    @Test func `writes overhead on and off exactly as the racer's encoder does`() throws {
        #expect(try ClientMessage.overhead(Overhead(on: true)).encoded() == #"{"on":true,"type":"overhead"}"#)
        #expect(try ClientMessage.overhead(Overhead(on: false)).encoded() == #"{"on":false,"type":"overhead"}"#)
    }

    @Test func `writes run control exactly as the racer's encoder does`() throws {
        #expect(
            try ClientMessage.startRun(StartRun(preset: "follow-h15", laps: 2, record: true)).encoded()
                == #"{"laps":2,"preset":"follow-h15","record":true,"type":"start_run"}"#,
        )
        #expect(try ClientMessage.stopRun.encoded() == #"{"type":"stop_run"}"#)
    }

    @Test func `writes the wheel ramp exactly as the racer's encoder does`() throws {
        #expect(
            try ClientMessage.setManualRise(SetManualRise(perS: 1.5)).encoded()
                == #"{"per_s":1.5,"type":"set_manual_rise"}"#,
        )
    }

    @Test func `writes an imu sample`() throws {
        let imu = Imu(
            t: 1_765_700_000.125,
            gyro: SIMD3(0.1, -0.2, 0.3),
            accel: SIMD3(0.4, 0.5, -0.6),
            gravity: SIMD3(0, -9.80665, 0),
        )
        #expect(try object(ClientMessage.imu(imu).encoded()) == [
            "type": "imu", "t": 1_765_700_000.125,
            "gyro_x": 0.1, "gyro_y": -0.2, "gyro_z": 0.3,
            "accel_x": 0.4, "accel_y": 0.5, "accel_z": -0.6,
            "gravity_x": 0, "gravity_y": -9.80665, "gravity_z": 0,
        ])
    }

    @Test func `writes a pose`() throws {
        let pose = Pose(
            t: 1_765_700_000.5,
            position: SIMD3(1, 0.1, -2),
            orientation: SIMD4(0, 0.7071, 0, 0.7071),
            tracking: .notAvailable,
        )
        #expect(try object(ClientMessage.pose(pose).encoded()) == [
            "type": "pose", "t": 1_765_700_000.5, "x": 1, "y": 0.1, "z": -2,
            "qx": 0, "qy": 0.7071, "qz": 0, "qw": 0.7071, "tracking": "not_available",
        ])
    }

    @Test func `writes a marker with its corners in order`() throws {
        let marker = Marker(t: 2, payload: "M7", symbology: .dataMatrix, corners: [
            SIMD3(0, 0, 0), SIMD3(0.1, 0, 0), SIMD3(0.1, 0, 0.1), SIMD3(0, 0, 0.1),
        ])
        #expect(try object(ClientMessage.marker(marker).encoded()) == [
            "type": "marker", "t": 2, "payload": "M7", "symbology": "datamatrix",
            "x0": 0, "y0": 0, "z0": 0, "x1": 0.1, "y1": 0, "z1": 0,
            "x2": 0.1, "y2": 0, "z2": 0.1, "x3": 0, "y3": 0, "z3": 0.1,
        ])
    }

    @Test func `keeps the full precision of a Unix time`() throws {
        let encoded = try ClientMessage.pose(Pose(
            t: 1_765_700_000.123456,
            position: .zero,
            orientation: SIMD4(0, 0, 0, 1),
            tracking: .normal,
        )).encoded()
        #expect(try object(encoded)["t"] as? Double == 1_765_700_000.123456)
    }

    @Test(arguments: [Double.nan, .infinity, -.infinity])
    func `refuses a number that is not finite`(value: Double) {
        #expect(throws: WireError.self) {
            try ClientMessage.drive(Drive(left: value, right: 0)).encoded()
        }
    }
}

struct RacerDecodingTests {
    @Test func `reads hello, state and error`() throws {
        let hello = try text([
            "type": "hello", "name": "jetbot", "camera_width": 640, "camera_height": 480, "camera_fps": 30,
            "command_timeout_s": 0.3,
        ])
        #expect(try RacerMessage(decoding: hello) == .hello(Hello(
            name: "jetbot", cameraWidth: 640, cameraHeight: 480, cameraFps: 30, commandTimeoutS: 0.3,
        )))
        let expected = StateMessage(
            t: 1_765_000_000.25, left: 0.2, right: -0.1, estopped: false, maxDuty: 0.3, recording: nil,
            recordedFrames: 0, cameraFps: 29.5,
        )
        #expect(try RacerMessage(decoding: text(stateObject)) == .state(expected))
        var recording = expected
        recording.recording = "20261214-101500-lap"
        #expect(try RacerMessage(decoding: state(with: ["recording": "20261214-101500-lap"])) == .state(recording))
        #expect(try RacerMessage(decoding: #"{"type":"error","message":"the e-stop is engaged"}"#)
            == .error(ErrorMessage(message: "the e-stop is engaged")))
    }

    @Test func `reads run presets and run status`() throws {
        let preset = #"{"type":"run_preset","name":"follow-h15","mode":"follow","description":"zero losses"}"#
        #expect(try RacerMessage(decoding: preset) == .runPreset(RunPreset(
            name: "follow-h15", mode: "follow", description: "zero losses",
        )))
        #expect(try RacerMessage(decoding: text(runStatusObject)) == .runStatus(RunStatus(
            run: "r1", preset: "follow-h15", phase: .running, message: "", laps: 2, lap: 1, losses: 0,
            elapsedS: 21.5, lastLapS: 19.2, bestLapS: 19.2, startLine: false, curvature: -0.8, quality: 0.9,
        )))
        for phase in RunPhase.allCases {
            let decoded = try RacerMessage(decoding: runStatus(with: ["phase": phase.rawValue]))
            guard case let .runStatus(status) = decoded else {
                Issue.record("expected a run status, got \(decoded)")
                return
            }
            #expect(status.phase == phase)
            #expect(status.phase.isFinal == [.finished, .failed, .stopped].contains(phase))
        }
    }

    @Test func `reads a map pose`() throws {
        #expect(try RacerMessage(decoding: text(mapPoseObject)) == .mapPose(MapPose(
            run: "r1", x: 412.5, y: 230.25, heading: -1.5, s: 12.75, fit: 1.8,
        )))
    }

    @Test func `reads a pilot view with its scores and cell grid`() throws {
        #expect(try RacerMessage(decoding: text(pilotViewObject)) == .pilotView(PilotView(
            run: "r1", curvature: 0.4, quality: 1.7, dash: 0.8, startLine: true, left: 0.18, right: 0.12, look: 1.5,
            scores: pilotScores,
            cells: [.unseen, .edge, .road, .dark, .edge, .road, .road, .unseen],
            cellsWide: 4, cellsDeep: 2, xMin: -1, xMax: 1, zMin: 0.2, zMax: 1.8,
        )))
        #expect(PilotView.candidateCurvatures.count == 61)
        #expect(PilotView.candidateCurvatures.first == -3)
        #expect(PilotView.candidateCurvatures[30] == 0)
        #expect(PilotView.candidateCurvatures.last == 3)
    }

    @Test func `reads a wheel calibration`() throws {
        #expect(try RacerMessage(decoding: text(wheelCalibrationObject)) == .wheelCalibration(WheelCalibration(
            run: "r1", leftDeadband: 0.11, rightDeadband: 0.13, forward: 2.5, turn: 6.25, t: 1_765_700_000.5,
        )))
    }

    @Test func `grades a match by the wire's thresholds`() {
        #expect([1.61, 1.6, 1.2, 1.19, 0].map(MatchGrade.init(score:)) == [.good, .fair, .fair, .poor, .poor])
    }

    @Test func `tells presets that drive laps from calibration and watching`() {
        let modes = ["follow", "course", "adaptive", "calibrate", "watch"]
        let drives = modes.map { RunPreset(name: $0, mode: $0, description: "").drivesLaps }
        #expect(drives == [true, true, true, false, false])
    }

    @Test func `accepts an integer where a float is expected`() throws {
        let decoded = try RacerMessage(decoding: state(with: ["left": 0, "camera_fps": 30]))
        guard case let .state(state) = decoded else {
            Issue.record("expected a state, got \(decoded)")
            return
        }
        #expect(state.left == 0)
        #expect(state.cameraFps == 30)
    }

    static let malformed: [(String, String)] = [
        ("not JSON", "{"),
        ("not an object", "[1]"),
        ("a client message", #"{"type":"drive","left":0,"right":0}"#),
        ("no type", #"{"message":"x"}"#),
        ("a missing field", try! text(stateObject.filter { $0.key != "camera_fps" })),
        ("an extra field", try! state(with: ["speed": 1])),
        ("a string for a float", try! state(with: ["left": "0.2"])),
        ("a bool for a float", try! state(with: ["left": true])),
        ("a bool for an int", try! state(with: ["recorded_frames": true])),
        ("a fraction for an int", try! state(with: ["recorded_frames": 1.5])),
        (
            "a float for an int",
            #"{"type":"hello","name":"j","camera_width":640.0,"camera_height":480,"camera_fps":30,"command_timeout_s":0.3}"#,
        ),
        ("null for a string", #"{"type":"error","message":null}"#),
        ("a run preset missing its mode", #"{"type":"run_preset","name":"a","description":""}"#),
        (
            "a run preset with an extra field",
            #"{"type":"run_preset","name":"a","mode":"follow","description":"","laps":1}"#,
        ),
        ("a run status missing a field", try! text(runStatusObject.filter { $0.key != "start_line" })),
        ("a run status with an extra field", try! runStatus(with: ["speed": 1])),
        ("an unknown run phase", try! runStatus(with: ["phase": "paused"])),
        ("a fraction for a lap count", try! runStatus(with: ["lap": 1.5])),
        ("a map pose missing its fit", try! text(mapPoseObject.filter { $0.key != "fit" })),
        ("a map pose with an extra field", try! text(mapPoseObject.merging(["z": 0]) { $1 })),
        ("a string for a map coordinate", try! text(mapPoseObject.merging(["x": "412"]) { $1 })),
        ("a pilot view missing its cells", try! text(pilotViewObject.filter { $0.key != "cells" })),
        ("a pilot view with an extra field", try! pilotView(with: ["speed": 1])),
        ("a pilot view with 60 scores", try! pilotView(with: [
            "scores": pilotScores.dropLast().map { "\($0)" }.joined(separator: ","),
        ])),
        ("a pilot view with 62 scores", try! pilotView(with: [
            "scores": (pilotScores + [0]).map { "\($0)" }.joined(separator: ","),
        ])),
        ("a pilot view with a word for a score", try! pilotView(with: [
            "scores": (["x"] + pilotScores.dropFirst().map { "\($0)" }).joined(separator: ","),
        ])),
        ("a pilot view with a score that is not finite", try! pilotView(with: [
            "scores": (["nan"] + pilotScores.dropFirst().map { "\($0)" }).joined(separator: ","),
        ])),
        ("a pilot view with an empty score", try! pilotView(with: [
            "scores": ([""] + pilotScores.dropFirst().map { "\($0)" }).joined(separator: ","),
        ])),
        ("a pilot view with too few cells", try! pilotView(with: ["cells": " g.dg.."])),
        ("a pilot view with too many cells", try! pilotView(with: ["cells": " g.dg..  "])),
        ("a pilot view with an unknown cell", try! pilotView(with: ["cells": " g.dg.x "])),
        ("a pilot view with an empty grid", try! pilotView(with: ["cells": "", "cells_wide": 0, "cells_deep": 0])),
        ("a pilot view with a fraction for its width", try! pilotView(with: ["cells_wide": 4.5])),
        ("a wheel calibration missing its turn", try! text(wheelCalibrationObject.filter { $0.key != "turn" })),
        (
            "a wheel calibration with a string for a deadband",
            try! text(wheelCalibrationObject.merging(["left_deadband": "0.1"]) { $1 }),
        ),
        ("a number for a bool", try! state(with: ["estopped": 0])),
        ("a number for an optional string", try! state(with: ["recording": 5])),
        (
            "a float too large to be finite",
            try! state(with: ["t": 0]).replacingOccurrences(of: #""t":0"#, with: #""t":1e400"#),
        ),
    ]

    @Test(arguments: malformed)
    func `refuses a malformed message`(_: String, text: String) {
        #expect(throws: WireError.self) {
            try RacerMessage(decoding: text)
        }
    }
}

struct FrameTests {
    @Test func `reads a frame built byte by byte`() throws {
        // seq 258 as little-endian uint32, t = 1.5 as little-endian float64, then three JPEG bytes.
        let bytes = Data([
            0x02, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xF8, 0x3F, 0xFF, 0xD8, 0xD9,
        ])
        let frame = try Frame(decoding: bytes)
        #expect(frame.seq == 258)
        #expect(frame.t == 1.5)
        #expect(frame.jpeg == Data([0xFF, 0xD8, 0xD9]))
    }

    @Test func `keeps the full precision of a Unix time and the largest sequence`() throws {
        var data = Data()
        withUnsafeBytes(of: UInt32.max.littleEndian) { data.append(contentsOf: $0) }
        withUnsafeBytes(of: 1_765_700_000.123456.bitPattern.littleEndian) { data.append(contentsOf: $0) }
        data.append(0xFF)
        let frame = try Frame(decoding: data)
        #expect(frame.seq == .max)
        #expect(frame.t == 1_765_700_000.123456)
    }

    @Test func `reads a frame from a slice of a larger buffer`() throws {
        let buffer = Data([0xAA, 0x01, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xF0, 0x3F, 0x42])
        let frame = try Frame(decoding: buffer.dropFirst())
        #expect(frame.seq == 1)
        #expect(frame.t == 1)
        #expect(frame.jpeg == Data([0x42]))
    }

    @Test func `refuses a message with no picture after the header`() {
        #expect(throws: WireError.self) {
            try Frame(decoding: Data(count: Frame.headerSize))
        }
    }

    @Test func `writes a frame that reads back the same`() throws {
        let frame = Frame(seq: 258, t: 1_765_700_000.123456, jpeg: Data([0xFF, 0xD8, 0xD9]))
        #expect(try Frame(decoding: frame.encoded()) == frame)
    }
}

struct OverheadPictureTests {
    @Test func `writes the tag, then the header exactly as the wire does`() {
        let data = Frame(seq: 7, t: 1_797_248_000.25, jpeg: Data([0xFF, 0xD8])).encodedOverhead()
        #expect(data.prefix(4) == Data("OVHD".utf8))
        #expect(data.dropFirst(4).prefix(Frame.headerSize).map { String(format: "%02x", $0) }.joined()
            == "0700000000001000f5c7da41")
        #expect(data.suffix(2) == Data([0xFF, 0xD8]))
    }

    @Test func `reads back what it writes`() throws {
        let picture = Frame(seq: .max, t: 1_797_248_000.123456, jpeg: Data([0xFF, 0xD8, 0xFF, 0xD9]))
        #expect(try Frame(decodingOverhead: picture.encodedOverhead()) == picture)
    }

    @Test func `tells an overhead picture from a camera frame`() {
        let frame = Frame(seq: 7, t: 1.5, jpeg: Data([0xFF]))
        #expect(Frame.isOverhead(frame.encodedOverhead()))
        #expect(!Frame.isOverhead(frame.encoded()))
        #expect(throws: WireError.self) {
            try Frame(decodingOverhead: frame.encoded())
        }
    }

    @Test func `refuses an overhead picture with no picture after the header`() {
        #expect(throws: WireError.self) {
            try Frame(decodingOverhead: Frame.overheadTag + Data(count: Frame.headerSize))
        }
    }
}

struct RunLabelTests {
    @Test(arguments: ["lap", "lap_1", "a-b", "0", String(repeating: "x", count: 40)])
    func `accepts what the racer accepts`(label: String) {
        #expect(RunLabel.isValid(label))
    }

    @Test(arguments: ["", "Lap", "lap 1", "lap.1", "läp", String(repeating: "x", count: 41)])
    func `refuses what the racer refuses`(label: String) {
        #expect(!RunLabel.isValid(label))
    }
}
