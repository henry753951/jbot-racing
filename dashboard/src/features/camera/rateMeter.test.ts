import { describe, expect, it } from "vitest";

import { RATE_WINDOW_MS, RateMeter } from "./rateMeter";

describe("rate meter", () => {
  it("counts events per second and the median value over the window", () => {
    const meter = new RateMeter();
    [80, 120, 100, 90].forEach((latency, i) => meter.add(i * 100, latency));
    expect(meter.summary(400)).toEqual({
      perSecond: 4 / (RATE_WINDOW_MS / 1000),
      medianValue: 100,
    });
  });

  it("forgets events older than the window", () => {
    const meter = new RateMeter();
    meter.add(0, 50);
    meter.add(RATE_WINDOW_MS, 70);
    expect(meter.summary(RATE_WINDOW_MS)?.medianValue).toBe(70);
    expect(meter.summary(RATE_WINDOW_MS * 2)).toBeUndefined();
  });
});
