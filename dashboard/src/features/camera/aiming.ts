export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** A line from (x1, y1) to (x2, y2). */
export type Segment = readonly [x1: number, y1: number, x2: number, y2: number];

/** The largest rect of `aspect` (width / height) centred in `area`: the picture, letterboxed. */
export function containRect(aspect: number, area: { width: number; height: number }): Rect {
  const width = Math.min(area.width, area.height * aspect);
  const height = width / aspect;
  return { x: (area.width - width) / 2, y: (area.height - height) / 2, width, height };
}

export interface Aiming {
  lines: Segment[];
  /** The crosshair's ring, centred on the picture. */
  ring: { x: number; y: number; radius: number };
}

/**
 * The aiming overlay on a picture drawn at `area`: a vertical line through the
 * centre, horizontal lines at a third and two thirds of the height, and a
 * crosshair of `crossSize` (a ring and its arms) at the centre. The operator
 * lines the camera pitch up against them.
 */
export function aimingOverlay(area: Rect, crossSize: number): Aiming {
  const centreX = area.x + area.width / 2;
  const centreY = area.y + area.height / 2;
  const right = area.x + area.width;
  const third = (n: number) => area.y + (area.height * n) / 3;
  const half = crossSize / 2;
  return {
    lines: [
      [centreX, area.y, centreX, area.y + area.height],
      [area.x, third(1), right, third(1)],
      [area.x, third(2), right, third(2)],
      [centreX - half, centreY, centreX + half, centreY],
    ],
    ring: { x: centreX, y: centreY, radius: half / 2 },
  };
}
