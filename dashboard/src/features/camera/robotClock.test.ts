import { describe, expect, it } from "vitest";

import { CLOCK_WINDOW_MS, RobotClock } from "./robotClock";

// The robot's clock runs 90 s ahead of the laptop's.
const AHEAD_MS = 90_000;

describe("robot clock", () => {
  it("is unknown before the first state", () => {
    expect(new RobotClock().robotSeconds(0)).toBeUndefined();
  });

  it("follows the state that arrived fastest, whatever the clocks say", () => {
    const clock = new RobotClock();
    // Sent at local 1000 ms (robot 91 s), 1100 and 1200; arrived 40, 5 and 25 ms later.
    clock.add((1_000 + AHEAD_MS) / 1000, 1_040);
    clock.add((1_100 + AHEAD_MS) / 1000, 1_105);
    clock.add((1_200 + AHEAD_MS) / 1000, 1_225);
    expect(clock.robotSeconds(2_000)).toBeCloseTo((2_000 - 5 + AHEAD_MS) / 1000, 6);
  });

  it("forgets states older than the window", () => {
    const clock = new RobotClock();
    clock.add((1_000 + AHEAD_MS) / 1000, 1_000);
    clock.add((1_000 + CLOCK_WINDOW_MS + AHEAD_MS) / 1000, 1_000 + CLOCK_WINDOW_MS + 50);
    expect(clock.robotSeconds(5_000)).toBeCloseTo((5_000 - 50 + AHEAD_MS) / 1000, 6);
  });
});
