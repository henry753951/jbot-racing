/** Samples are summarised over this window. */
export const RATE_WINDOW_MS = 2_000;

export interface RateSummary {
  perSecond: number;
  /** Median of the values given with the samples, if any had one. */
  medianValue: number | undefined;
}

/**
 * Events per second over the last `RATE_WINDOW_MS`, with the median of a value
 * that came with each (a latency, say). Cheap to feed at every event; read it
 * at a slow refresh.
 */
export class RateMeter {
  readonly #samples: { atMs: number; value: number | undefined }[] = [];

  add(atMs: number, value?: number): void {
    this.#samples.push({ atMs, value });
    this.#forget(atMs);
  }

  /** Undefined once nothing arrived within the window. */
  summary(nowMs: number): RateSummary | undefined {
    this.#forget(nowMs);
    if (this.#samples.length === 0) return undefined;
    const values = this.#samples
      .map((sample) => sample.value)
      .filter((value) => value !== undefined)
      .sort((a, b) => a - b);
    return {
      perSecond: this.#samples.length / (RATE_WINDOW_MS / 1000),
      medianValue: values.length === 0 ? undefined : values[Math.floor(values.length / 2)],
    };
  }

  #forget(nowMs: number): void {
    while (
      this.#samples.length > 0 &&
      (this.#samples[0]?.atMs ?? nowMs) <= nowMs - RATE_WINDOW_MS
    ) {
      this.#samples.shift();
    }
  }
}
