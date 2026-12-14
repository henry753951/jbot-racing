/** How long a state's arrival counts towards the estimate. */
export const CLOCK_WINDOW_MS = 2_000;

/**
 * The robot's clock as seen from this page, from the racer's states: each
 * says what time it was on the robot when it was sent. The robot and the
 * laptop need not agree on the time, so the offset comes from the
 * fastest-arriving state in the last `CLOCK_WINDOW_MS`; times read from it run
 * behind the robot by that state's network delay. All times are Unix, local
 * ones in ms (`Date.now()`), the robot's in seconds as the wire carries them.
 */
export class RobotClock {
  readonly #samples: { atMs: number; offsetMs: number }[] = [];

  /** A state stamped `robotSeconds` arrived at `atMs`. */
  add(robotSeconds: number, atMs: number): void {
    this.#samples.push({ atMs, offsetMs: robotSeconds * 1000 - atMs });
    while ((this.#samples[0]?.atMs ?? atMs) <= atMs - CLOCK_WINDOW_MS) this.#samples.shift();
  }

  /** The robot's time at local `atMs`; undefined before the first state. */
  robotSeconds(atMs: number): number | undefined {
    if (this.#samples.length === 0) return undefined;
    const offsetMs = Math.max(...this.#samples.map((sample) => sample.offsetMs));
    return (atMs + offsetMs) / 1000;
  }
}
