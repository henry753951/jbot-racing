import { describe, expect, it } from "vitest";

import { decodeRacer, encodeClient, RUN_LABEL, WireError } from "./messages";
import type { ClientMessage } from "./messages";

const STATE = {
  type: "state",
  t: 1_765_000_000.25,
  left: 0.2,
  right: -0.1,
  estopped: false,
  max_duty: 0.3,
  recording: null,
  recorded_frames: 0,
  camera_fps: 29.5,
};

describe("encodeClient", () => {
  it("writes each client message with exactly the fields the racer expects", () => {
    const messages: ClientMessage[] = [
      { type: "drive", left: 0.5, right: -0.25 },
      { type: "manual_drive", left: 0.5, right: -0.25 },
      { type: "estop", engaged: true },
      { type: "set_max_duty", max_duty: 0.4 },
      { type: "record", on: true, label: "lap_1" },
      { type: "video", on: false },
    ];
    expect(messages.map((message) => JSON.parse(encodeClient(message)) as unknown)).toEqual([
      { type: "drive", left: 0.5, right: -0.25 },
      { type: "manual_drive", left: 0.5, right: -0.25 },
      { type: "estop", engaged: true },
      { type: "set_max_duty", max_duty: 0.4 },
      { type: "record", on: true, label: "lap_1" },
      { type: "video", on: false },
    ]);
  });

  it("leaves out properties that are not part of the message", () => {
    const drive = { type: "drive", left: 0, right: 0, extra: 1 } as ClientMessage;
    expect(encodeClient(drive)).toBe('{"type":"drive","left":0,"right":0}');
  });
});

describe("decodeRacer", () => {
  it("reads the run messages the phone uses", () => {
    const preset = { type: "run_preset", name: "follow-h15", mode: "follow", description: "x" };
    expect(decodeRacer(JSON.stringify(preset))).toEqual(preset);
    const status = {
      type: "run_status",
      run: "r",
      preset: "follow-h15",
      phase: "running",
      message: "",
      laps: 2,
      lap: 1,
      losses: 0,
      elapsed_s: 20.5,
      last_lap_s: 19.1,
      best_lap_s: 19.1,
      start_line: false,
      curvature: -0.5,
      quality: 0.9,
    };
    expect(decodeRacer(JSON.stringify(status))).toEqual(status);
  });

  it("reads hello, state and error", () => {
    const hello = {
      type: "hello",
      name: "jetbot",
      camera_width: 640,
      camera_height: 480,
      camera_fps: 30,
      command_timeout_s: 0.3,
    };
    expect(decodeRacer(JSON.stringify(hello))).toEqual(hello);
    expect(decodeRacer(JSON.stringify(STATE))).toEqual(STATE);
    expect(decodeRacer(JSON.stringify({ ...STATE, recording: "20261214-101500-lap" }))).toEqual({
      ...STATE,
      recording: "20261214-101500-lap",
    });
    expect(decodeRacer('{"type":"error","message":"the e-stop is engaged"}')).toEqual({
      type: "error",
      message: "the e-stop is engaged",
    });
  });

  it("accepts an integer where a float is expected", () => {
    expect(decodeRacer(JSON.stringify({ ...STATE, left: 0, camera_fps: 30 }))).toMatchObject({
      left: 0,
      camera_fps: 30,
    });
  });

  it.each([
    ["not JSON", "{"],
    ["not an object", "[1]"],
    ["a client message", '{"type":"drive","left":0,"right":0}'],
    ["no type", '{"message":"x"}'],
    ["a missing field", JSON.stringify({ ...STATE, camera_fps: undefined })],
    ["an extra field", JSON.stringify({ ...STATE, speed: 1 })],
    ["a string for a float", JSON.stringify({ ...STATE, left: "0.2" })],
    ["a bool for an int", JSON.stringify({ ...STATE, recorded_frames: true })],
    ["a fraction for an int", JSON.stringify({ ...STATE, recorded_frames: 1.5 })],
    ["null for a string", '{"type":"error","message":null}'],
    ["a number for a bool", JSON.stringify({ ...STATE, estopped: 0 })],
  ])("refuses %s", (_, text) => {
    expect(() => decodeRacer(text)).toThrow(WireError);
  });
});

describe("RUN_LABEL", () => {
  it("allows what the racer allows", () => {
    expect(["lap", "lap_2-left", "a".repeat(40)].every((label) => RUN_LABEL.test(label))).toBe(
      true,
    );
    expect(
      ["", "Lap", "lap 2", "a".repeat(41), "lap.1"].some((label) => RUN_LABEL.test(label)),
    ).toBe(false);
  });
});
