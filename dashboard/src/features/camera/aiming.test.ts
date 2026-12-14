import { describe, expect, it } from "vitest";

import { aimingOverlay, containRect } from "./aiming";

describe("containRect", () => {
  it("fills an area of the picture's shape", () => {
    expect(containRect(4 / 3, { width: 400, height: 300 })).toEqual({
      x: 0,
      y: 0,
      width: 400,
      height: 300,
    });
  });

  it("letterboxes a wide picture in a tall area, bars above and below", () => {
    expect(containRect(4 / 3, { width: 400, height: 500 })).toEqual({
      x: 0,
      y: 100,
      width: 400,
      height: 300,
    });
  });

  it("pillarboxes it in a wide area, bars at the sides", () => {
    expect(containRect(4 / 3, { width: 800, height: 300 })).toEqual({
      x: 200,
      y: 0,
      width: 400,
      height: 300,
    });
  });
});

describe("aimingOverlay", () => {
  it("draws on the picture, not the bars around it", () => {
    expect(aimingOverlay({ x: 200, y: 0, width: 400, height: 300 }, 20)).toEqual({
      lines: [
        [400, 0, 400, 300],
        [200, 100, 600, 100],
        [200, 200, 600, 200],
        [390, 150, 410, 150],
      ],
      ring: { x: 400, y: 150, radius: 5 },
    });
  });
});
