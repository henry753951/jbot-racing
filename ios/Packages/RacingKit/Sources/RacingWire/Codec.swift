import Foundation

public extension ClientMessage {
    /// One JSON object carrying exactly the message's fields and its `type`, which is what
    /// the racer accepts. Throws `WireError` when a number is not finite, which the racer
    /// would refuse.
    func encoded() throws(WireError) -> String {
        var object: [String: Any] = ["type": typeName]
        for (name, value) in fields {
            switch value {
            case let .float(number):
                guard number.isFinite else { throw WireError("\(typeName).\(name): \(number) is not finite") }
                object[name] = number
            case let .int(number):
                object[name] = number
            case let .bool(flag):
                object[name] = flag
            case let .string(text):
                object[name] = text
            }
        }
        do {
            let data = try JSONSerialization.data(withJSONObject: object, options: [.sortedKeys])
            return String(decoding: data, as: UTF8.self)
        } catch {
            throw WireError("\(typeName): \(error.localizedDescription)")
        }
    }

    var typeName: String {
        switch self {
        case .drive: "drive"
        case .manualDrive: "manual_drive"
        case .estop: "estop"
        case .setMaxDuty: "set_max_duty"
        case .setManualRise: "set_manual_rise"
        case .record: "record"
        case .video: "video"
        case .overhead: "overhead"
        case .startRun: "start_run"
        case .stopRun: "stop_run"
        case .imu: "imu"
        case .pose: "pose"
        case .marker: "marker"
        }
    }

    private var fields: [(String, FieldValue)] {
        switch self {
        case let .drive(drive), let .manualDrive(drive):
            return [("left", .float(drive.left)), ("right", .float(drive.right))]
        case let .estop(estop):
            return [("engaged", .bool(estop.engaged))]
        case let .setMaxDuty(message):
            return [("max_duty", .float(message.maxDuty))]
        case let .setManualRise(message):
            return [("per_s", .float(message.perS))]
        case let .record(record):
            return [("on", .bool(record.on)), ("label", .string(record.label))]
        case let .video(video):
            return [("on", .bool(video.on))]
        case let .overhead(overhead):
            return [("on", .bool(overhead.on))]
        case let .startRun(start):
            return [("preset", .string(start.preset)), ("laps", .int(start.laps)), ("record", .bool(start.record))]
        case .stopRun:
            return []
        case let .imu(imu):
            return [
                ("t", .float(imu.t)),
                ("gyro_x", .float(imu.gyroX)), ("gyro_y", .float(imu.gyroY)), ("gyro_z", .float(imu.gyroZ)),
                ("accel_x", .float(imu.accelX)), ("accel_y", .float(imu.accelY)), ("accel_z", .float(imu.accelZ)),
                ("gravity_x", .float(imu.gravityX)), ("gravity_y", .float(imu.gravityY)),
                ("gravity_z", .float(imu.gravityZ)),
            ]
        case let .pose(pose):
            return [
                ("t", .float(pose.t)),
                ("x", .float(pose.x)), ("y", .float(pose.y)), ("z", .float(pose.z)),
                ("qx", .float(pose.qx)), ("qy", .float(pose.qy)), ("qz", .float(pose.qz)), ("qw", .float(pose.qw)),
                ("tracking", .string(pose.tracking.rawValue)),
            ]
        case let .marker(marker):
            var fields: [(String, FieldValue)] = [
                ("t", .float(marker.t)),
                ("payload", .string(marker.payload)),
                ("symbology", .string(marker.symbology.rawValue)),
            ]
            for (index, corner) in marker.corners.enumerated() {
                fields += [
                    ("x\(index)", .float(corner.x)),
                    ("y\(index)", .float(corner.y)),
                    ("z\(index)", .float(corner.z)),
                ]
            }
            return fields
        }
    }
}

private enum FieldValue {
    case float(Double)
    case int(Int)
    case bool(Bool)
    case string(String)
}

public extension RacerMessage {
    /// The racer message `text` encodes. Throws `WireError` unless it names a racer message
    /// type and carries exactly its fields with the right JSON types, as the Python decoder
    /// does: floats must be finite, and an int field refuses `1.0` as Python's does.
    init(decoding text: String) throws(WireError) {
        let raw: Any
        do {
            raw = try JSONSerialization.jsonObject(with: Data(text.utf8))
        } catch {
            throw WireError("not JSON: \(error.localizedDescription)")
        }
        guard var body = raw as? [String: Any] else { throw WireError("not a JSON object") }
        let type = body.removeValue(forKey: "type")
        switch type as? String {
        case "hello":
            let fields = try Fields(
                "hello",
                body,
                ["name", "camera_width", "camera_height", "camera_fps", "command_timeout_s"],
            )
            self = try .hello(Hello(
                name: fields.string("name"),
                cameraWidth: fields.int("camera_width"),
                cameraHeight: fields.int("camera_height"),
                cameraFps: fields.int("camera_fps"),
                commandTimeoutS: fields.float("command_timeout_s"),
            ))
        case "state":
            let fields = try Fields(
                "state",
                body,
                ["t", "left", "right", "estopped", "max_duty", "recording", "recorded_frames", "camera_fps"],
            )
            self = try .state(StateMessage(
                t: fields.float("t"),
                left: fields.float("left"),
                right: fields.float("right"),
                estopped: fields.bool("estopped"),
                maxDuty: fields.float("max_duty"),
                recording: fields.optionalString("recording"),
                recordedFrames: fields.int("recorded_frames"),
                cameraFps: fields.float("camera_fps"),
            ))
        case "run_preset":
            let fields = try Fields("run_preset", body, ["name", "mode", "description"])
            self = try .runPreset(RunPreset(
                name: fields.string("name"),
                mode: fields.string("mode"),
                description: fields.string("description"),
            ))
        case "run_status":
            let fields = try Fields(
                "run_status",
                body,
                [
                    "run", "preset", "phase", "message", "laps", "lap", "losses", "elapsed_s", "last_lap_s",
                    "best_lap_s", "start_line", "curvature", "quality",
                ],
            )
            self = try .runStatus(RunStatus(
                run: fields.string("run"),
                preset: fields.string("preset"),
                phase: fields.phase("phase"),
                message: fields.string("message"),
                laps: fields.int("laps"),
                lap: fields.int("lap"),
                losses: fields.int("losses"),
                elapsedS: fields.float("elapsed_s"),
                lastLapS: fields.float("last_lap_s"),
                bestLapS: fields.float("best_lap_s"),
                startLine: fields.bool("start_line"),
                curvature: fields.float("curvature"),
                quality: fields.float("quality"),
            ))
        case "map_pose":
            let fields = try Fields("map_pose", body, ["run", "x", "y", "heading", "s", "fit"])
            self = try .mapPose(MapPose(
                run: fields.string("run"),
                x: fields.float("x"),
                y: fields.float("y"),
                heading: fields.float("heading"),
                s: fields.float("s"),
                fit: fields.float("fit"),
            ))
        case "pilot_view":
            let fields = try Fields(
                "pilot_view",
                body,
                [
                    "run", "curvature", "quality", "dash", "start_line", "left", "right", "look", "scores", "cells",
                    "cells_wide", "cells_deep", "x_min", "x_max", "z_min", "z_max",
                ],
            )
            let cellsWide = try fields.int("cells_wide")
            let cellsDeep = try fields.int("cells_deep")
            self = try .pilotView(PilotView(
                run: fields.string("run"),
                curvature: fields.float("curvature"),
                quality: fields.float("quality"),
                dash: fields.float("dash"),
                startLine: fields.bool("start_line"),
                left: fields.float("left"),
                right: fields.float("right"),
                look: fields.float("look"),
                scores: fields.scores("scores", count: PilotView.candidateCurvatures.count),
                cells: fields.cells("cells", wide: cellsWide, deep: cellsDeep),
                cellsWide: cellsWide,
                cellsDeep: cellsDeep,
                xMin: fields.float("x_min"),
                xMax: fields.float("x_max"),
                zMin: fields.float("z_min"),
                zMax: fields.float("z_max"),
            ))
        case "wheel_calibration":
            let fields = try Fields(
                "wheel_calibration",
                body,
                ["run", "left_deadband", "right_deadband", "forward", "turn", "t"],
            )
            self = try .wheelCalibration(WheelCalibration(
                run: fields.string("run"),
                leftDeadband: fields.float("left_deadband"),
                rightDeadband: fields.float("right_deadband"),
                forward: fields.float("forward"),
                turn: fields.float("turn"),
                t: fields.float("t"),
            ))
        case "error":
            let fields = try Fields("error", body, ["message"])
            self = try .error(ErrorMessage(message: fields.string("message")))
        default:
            throw WireError("unknown type \(type.map { "\($0)" } ?? "nil")")
        }
    }
}

/// The body of one message, checked to carry exactly `expected` keys.
private struct Fields {
    let type: String
    let body: [String: Any]

    init(_ type: String, _ body: [String: Any], _ expected: [String]) throws(WireError) {
        guard Set(body.keys) == Set(expected) else {
            throw WireError("\(type): expected fields \(expected.sorted()), got \(body.keys.sorted())")
        }
        self.type = type
        self.body = body
    }

    func string(_ key: String) throws(WireError) -> String {
        guard let value = body[key] as? String else { throw invalid(key, "str") }
        return value
    }

    func optionalString(_ key: String) throws(WireError) -> String? {
        if body[key] is NSNull { return nil }
        return try string(key)
    }

    func phase(_ key: String) throws(WireError) -> RunPhase {
        guard let phase = try RunPhase(rawValue: string(key)) else { throw invalid(key, "run phase") }
        return phase
    }

    func bool(_ key: String) throws(WireError) -> Bool {
        guard let number = body[key] as? NSNumber, Self.isBool(number) else { throw invalid(key, "bool") }
        return number.boolValue
    }

    func int(_ key: String) throws(WireError) -> Int {
        guard let number = body[key] as? NSNumber, !Self.isBool(number), !CFNumberIsFloatType(number) else {
            throw invalid(key, "int")
        }
        return number.intValue
    }

    func float(_ key: String) throws(WireError) -> Double {
        guard let number = body[key] as? NSNumber, !Self.isBool(number), number.doubleValue.isFinite else {
            throw invalid(key, "float")
        }
        return number.doubleValue
    }

    /// Exactly `count` finite numbers, comma-separated.
    func scores(_ key: String, count: Int) throws(WireError) -> [Double] {
        let parts = try string(key).split(separator: ",", omittingEmptySubsequences: false)
        guard parts.count == count else { throw invalid(key, "list of \(count) scores") }
        var scores: [Double] = []
        scores.reserveCapacity(count)
        for part in parts {
            guard let score = Double(part), score.isFinite else { throw invalid(key, "list of \(count) scores") }
            scores.append(score)
        }
        return scores
    }

    /// A grid of `wide` × `deep` cell characters, at least one of each.
    func cells(_ key: String, wide: Int, deep: Int) throws(WireError) -> [PilotView.Cell] {
        let text = try string(key)
        guard wide > 0, deep > 0, text.count == wide * deep else {
            throw invalid(key, "grid of \(wide) × \(deep) cells")
        }
        var cells: [PilotView.Cell] = []
        cells.reserveCapacity(text.count)
        for character in text {
            guard let cell = PilotView.Cell(rawValue: character) else { throw invalid(key, "grid of cells") }
            cells.append(cell)
        }
        return cells
    }

    private static func isBool(_ number: NSNumber) -> Bool {
        CFGetTypeID(number) == CFBooleanGetTypeID()
    }

    private func invalid(_ key: String, _ kind: String) -> WireError {
        WireError("\(type).\(key): \(body[key].map { "\($0)" } ?? "nil") is not a valid \(kind)")
    }
}
