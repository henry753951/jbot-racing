/** Stick deflection in the unit disc: +x right, +y forward. */
export interface Stick {
  x: number;
  y: number;
}

/** Wheel duty in [-1, 1], as the racer takes it; positive drives forward. */
export interface WheelDuty {
  left: number;
  right: number;
}

export type DriveKey = "forward" | "back" | "left" | "right";

const KEY_CODES: Readonly<Record<string, DriveKey>> = {
  KeyW: "forward",
  ArrowUp: "forward",
  KeyS: "back",
  ArrowDown: "back",
  KeyA: "left",
  ArrowLeft: "left",
  KeyD: "right",
  ArrowRight: "right",
};

/** Deflections smaller than this are a resting thumb, not a request to creep. */
const DEAD_ZONE = 0.12;

/** The drive key a `KeyboardEvent.code` stands for, by position so WASD works on any layout. */
export function driveKeyFor(code: string): DriveKey | undefined {
  return KEY_CODES[code];
}

function clampToDisc(x: number, y: number): Stick {
  const length = Math.hypot(x, y);
  return length > 1 ? { x: x / length, y: y / length } : { x, y };
}

/** Stick for a pointer `dx`, `dy` pixels from the pad centre (screen axes, +y down). */
export function pointerStick(dx: number, dy: number, radius: number): Stick {
  return clampToDisc(dx / radius, -dy / radius);
}

export function keysStick(keys: ReadonlySet<DriveKey>): Stick {
  const axis = (positive: DriveKey, negative: DriveKey) =>
    Number(keys.has(positive)) - Number(keys.has(negative));
  return clampToDisc(axis("right", "left"), axis("forward", "back"));
}

/**
 * Wheel duty for a stick deflection: forward is throttle, right turns right
 * (left wheel faster). Mixed as throttle ± turn, scaled down together so
 * neither wheel exceeds 1, which keeps the curve; then times `scale` in
 * (0, 1]. The racer still clamps the result to its `max_duty`.
 */
export function stickDuty(stick: Stick, scale: number): WheelDuty {
  if (Math.hypot(stick.x, stick.y) < DEAD_ZONE) return { left: 0, right: 0 };
  const left = stick.y + stick.x;
  const right = stick.y - stick.x;
  const peak = Math.max(1, Math.abs(left), Math.abs(right));
  return { left: (left / peak) * scale, right: (right / peak) * scale };
}
