/**
 * The racer's JSON messages, mirrored by hand from `wire/src/jbot_racing_wire/messages.py`
 * and `codec.py`. This directory is the one place in the dashboard that copies `wire/`: a
 * change there updates it and its tests in the same PR. Python's `Record` and `Error` are
 * `RecordMessage` and `ErrorMessage` here, so they do not shadow the TypeScript globals.
 */

export const WS_PATH = "/ws";

/** Wheel duty in [-1, 1]; positive drives forward. The racer clamps it to `max_duty`. */
export interface Drive {
  type: "drive";
  left: number;
  right: number;
}

/**
 * A person's stick, one command per wheel in [-1, 1]. The racer turns it into duty with the
 * robot's wheel calibration (deadband, how fast a wheel may speed up), then treats it as a
 * `Drive`.
 */
export interface ManualDrive {
  type: "manual_drive";
  left: number;
  right: number;
}

export interface Estop {
  type: "estop";
  engaged: boolean;
}

/** New duty limit in (0, 1]. */
export interface SetMaxDuty {
  type: "set_max_duty";
  max_duty: number;
}

/** Start (`on`) or stop a run; `label` must match `RUN_LABEL`. */
export interface RecordMessage {
  type: "record";
  on: boolean;
  label: string;
}

/** Start or stop camera frames on this connection. Off until asked for. */
export interface Video {
  type: "video";
  on: boolean;
}

/** Once per connection. `camera_fps` is the configured rate. */
export interface Hello {
  type: "hello";
  name: string;
  camera_width: number;
  camera_height: number;
  camera_fps: number;
  command_timeout_s: number;
}

/**
 * At 10 Hz. `t` is the robot's Unix time in seconds; `left`/`right` are the duty the motors
 * have now, after the safety rules; `recording` is the current run's name; `camera_fps` is
 * measured, 0 while the camera delivers nothing.
 */
export interface State {
  type: "state";
  t: number;
  left: number;
  right: number;
  estopped: boolean;
  max_duty: number;
  recording: string | null;
  recorded_frames: number;
  camera_fps: number;
}

/** One way the onboard pilot can drive, offered for `start_run`; sent after `hello`. */
export interface RunPreset {
  type: "run_preset";
  name: string;
  mode: string;
  description: string;
}

/** How the run started from a client is going; see `RunStatus` in the Python wire. */
export interface RunStatus {
  type: "run_status";
  run: string;
  preset: string;
  phase: string;
  message: string;
  laps: number;
  lap: number;
  losses: number;
  elapsed_s: number;
  last_lap_s: number;
  best_lap_s: number;
  start_line: boolean;
  curvature: number;
  quality: number;
}

/** Where the pilot of the run places the robot on the poster map; see `MapPose` in Python. */
export interface MapPose {
  type: "map_pose";
  run: string;
  x: number;
  y: number;
  heading: number;
  s: number;
  fit: number;
}

/** What the run's pilot sees; see `PilotView` in Python. */
export interface PilotView {
  type: "pilot_view";
  run: string;
  curvature: number;
  quality: number;
  dash: number;
  start_line: boolean;
  left: number;
  right: number;
  look: number;
  scores: string;
  cells: string;
  cells_wide: number;
  cells_deep: number;
  x_min: number;
  x_max: number;
  z_min: number;
  z_max: number;
}

/** What a wheel calibration measured; see `WheelCalibration` in Python. */
export interface WheelCalibration {
  type: "wheel_calibration";
  run: string;
  left_deadband: number;
  right_deadband: number;
  forward: number;
  turn: number;
  t: number;
}

/** A request the racer refused, and why. */
export interface ErrorMessage {
  type: "error";
  message: string;
}

export type ClientMessage = Drive | ManualDrive | Estop | SetMaxDuty | RecordMessage | Video;
export type RacerMessage =
  Hello | State | RunPreset | RunStatus | MapPose | PilotView | WheelCalibration | ErrorMessage;

/** What the racer accepts as a run label. */
export const RUN_LABEL = /^[a-z0-9_-]{1,40}$/;

/** Text or a frame that is not a valid message of the expected kind. */
export class WireError extends Error {
  override readonly name = "WireError";
}

type FieldKind = "str" | "int" | "float" | "bool" | "str?";

const RACER_FIELDS: {
  readonly [Type in RacerMessage["type"]]: Readonly<
    Record<Exclude<keyof Extract<RacerMessage, { type: Type }>, "type">, FieldKind>
  >;
} = {
  hello: {
    name: "str",
    camera_width: "int",
    camera_height: "int",
    camera_fps: "int",
    command_timeout_s: "float",
  },
  state: {
    t: "float",
    left: "float",
    right: "float",
    estopped: "bool",
    max_duty: "float",
    recording: "str?",
    recorded_frames: "int",
    camera_fps: "float",
  },
  run_preset: { name: "str", mode: "str", description: "str" },
  run_status: {
    run: "str",
    preset: "str",
    phase: "str",
    message: "str",
    laps: "int",
    lap: "int",
    losses: "int",
    elapsed_s: "float",
    last_lap_s: "float",
    best_lap_s: "float",
    start_line: "bool",
    curvature: "float",
    quality: "float",
  },
  map_pose: { run: "str", x: "float", y: "float", heading: "float", s: "float", fit: "float" },
  pilot_view: {
    run: "str",
    curvature: "float",
    quality: "float",
    dash: "float",
    start_line: "bool",
    left: "float",
    right: "float",
    look: "float",
    scores: "str",
    cells: "str",
    cells_wide: "int",
    cells_deep: "int",
    x_min: "float",
    x_max: "float",
    z_min: "float",
    z_max: "float",
  },
  wheel_calibration: {
    run: "str",
    left_deadband: "float",
    right_deadband: "float",
    forward: "float",
    turn: "float",
    t: "float",
  },
  error: { message: "str" },
};

/**
 * One JSON object carrying exactly the message's fields: the racer refuses missing or
 * extra ones, so fields are picked by name rather than spreading the argument.
 */
export function encodeClient(message: ClientMessage): string {
  switch (message.type) {
    case "drive":
    case "manual_drive":
      return JSON.stringify({ type: message.type, left: message.left, right: message.right });
    case "estop":
      return JSON.stringify({ type: message.type, engaged: message.engaged });
    case "set_max_duty":
      return JSON.stringify({ type: message.type, max_duty: message.max_duty });
    case "record":
      return JSON.stringify({ type: message.type, on: message.on, label: message.label });
    case "video":
      return JSON.stringify({ type: message.type, on: message.on });
  }
}

function isValid(value: unknown, kind: FieldKind): boolean {
  switch (kind) {
    case "str":
      return typeof value === "string";
    case "str?":
      return value === null || typeof value === "string";
    case "bool":
      return typeof value === "boolean";
    case "int":
      return Number.isInteger(value);
    case "float":
      return typeof value === "number" && Number.isFinite(value);
  }
}

/**
 * The racer message `text` encodes. Throws WireError unless it names a racer message type
 * and carries exactly its fields with the right JSON types, as the Python decoder does.
 * JSON cannot tell `1.0` from `1` once parsed, so an int field also accepts `1.0`.
 */
export function decodeRacer(text: string): RacerMessage {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch (error) {
    throw new WireError(`not JSON: ${String(error)}`);
  }
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
    throw new WireError("not a JSON object");
  }
  const { type, ...body } = raw as Record<string, unknown>;
  if (typeof type !== "string" || !Object.hasOwn(RACER_FIELDS, type)) {
    throw new WireError(
      typeof type === "string" ? `unknown type "${type}"` : "type missing or not a string",
    );
  }
  const fields: Record<string, FieldKind> = RACER_FIELDS[type as RacerMessage["type"]];
  const expected = Object.keys(fields).sort();
  const received = Object.keys(body).sort();
  if (expected.join() !== received.join()) {
    throw new WireError(
      `${type}: expected fields ${expected.join(", ")}, got ${received.join(", ")}`,
    );
  }
  for (const [name, kind] of Object.entries(fields)) {
    if (!isValid(body[name], kind)) {
      throw new WireError(`${type}.${name}: ${JSON.stringify(body[name])} is not a valid ${kind}`);
    }
  }
  return { type, ...body } as RacerMessage;
}
