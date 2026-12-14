import { describe, expect, it } from "vitest";

import { driveKeyFor, keysStick, pointerStick, stickDuty } from "./stick";

describe("pointerStick", () => {
  it("maps screen offsets to stick axes with forward up", () => {
    expect(pointerStick(30, -15, 60)).toEqual({ x: 0.5, y: 0.25 });
  });

  it("stays inside the unit disc when the pointer leaves the pad", () => {
    const stick = pointerStick(300, 400, 50);
    expect(Math.hypot(stick.x, stick.y)).toBeCloseTo(1);
    expect(stick.x).toBeCloseTo(0.6);
    expect(stick.y).toBeCloseTo(-0.8);
  });
});

describe("keysStick", () => {
  it("drives full forward on one key", () => {
    expect(keysStick(new Set(["forward"]))).toEqual({ x: 0, y: 1 });
  });

  it("keeps a diagonal inside the unit disc", () => {
    const stick = keysStick(new Set(["forward", "right"]));
    expect(stick.x).toBeCloseTo(Math.SQRT1_2);
    expect(stick.y).toBeCloseTo(Math.SQRT1_2);
  });

  it("cancels opposite keys", () => {
    expect(keysStick(new Set(["left", "right", "back"]))).toEqual({ x: 0, y: -1 });
  });

  it("knows WASD by position and the arrow keys", () => {
    expect(["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "KeyQ"].map(driveKeyFor)).toEqual([
      "forward",
      "left",
      "back",
      "right",
      "forward",
      undefined,
    ]);
  });
});

describe("stickDuty", () => {
  it("drives both wheels forward, scaled", () => {
    expect(stickDuty({ x: 0, y: 1 }, 0.5)).toEqual({ left: 0.5, right: 0.5 });
    expect(stickDuty({ x: 0, y: -0.4 }, 1)).toEqual({ left: -0.4, right: -0.4 });
  });

  it("turns right by speeding up the left wheel", () => {
    expect(stickDuty({ x: 0.5, y: 0 }, 1)).toEqual({ left: 0.5, right: -0.5 });
  });

  it("scales a mix past full duty down, keeping the ratio between the wheels", () => {
    const { left, right } = stickDuty({ x: Math.SQRT1_2, y: Math.SQRT1_2 }, 0.8);
    expect(left).toBeCloseTo(0.8);
    expect(right).toBeCloseTo(0);
    const curve = stickDuty({ x: 0.3, y: 0.9 }, 1);
    expect(curve.left).toBeCloseTo(1);
    expect(curve.right).toBeCloseTo(0.5);
  });

  it("ignores a resting thumb near the centre", () => {
    expect(stickDuty({ x: 0.05, y: 0.05 }, 1)).toEqual({ left: 0, right: 0 });
  });
});
