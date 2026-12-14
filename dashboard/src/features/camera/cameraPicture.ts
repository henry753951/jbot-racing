import type { Frame } from "../../wire";

/** One decoded camera frame. Its bitmap is closed once a newer picture replaces it. */
export interface Picture {
  readonly bitmap: ImageBitmap;
  readonly seq: number;
  /** The robot's Unix time in seconds when the racer received the frame. */
  readonly t: number;
  /** The JPEG as the camera encoded it, for saving without a re-encode. */
  readonly jpeg: Uint8Array<ArrayBuffer>;
}

export type Decode = (jpeg: Uint8Array<ArrayBuffer>) => Promise<ImageBitmap>;

interface CameraPictureOptions {
  decode?: Decode;
  /** The picture is dropped when no newer frame was shown for this long. */
  expireAfterMs?: number;
}

export const PICTURE_EXPIRY_MS = 2_000;

/**
 * Records main-thread time for DevTools and `PerformanceObserver`, then drops
 * the entry from the timeline buffer, which would otherwise grow by two
 * entries a frame for as long as the page is open.
 */
export function measureSince(name: string, startMs: number): void {
  performance.measure(name, { start: startMs });
  performance.clearMeasures(name);
}

// The browser decodes a Blob off the main thread.
const decodeBitmap: Decode = (jpeg) => createImageBitmap(new Blob([jpeg], { type: "image/jpeg" }));

/**
 * The newest camera frame, decoded once for everything that shows it. Frames
 * arrive faster than they can matter, so this never queues: while a decode is
 * in flight only the newest waiting frame is kept. While inactive (picture
 * hidden, tab in the background) frames are dropped on arrival without
 * decoding and the last picture is released.
 *
 * Listeners run synchronously when the picture or the problem change; they
 * must not keep a bitmap after the picture changes.
 */
export class CameraPicture {
  readonly #decode: Decode;
  readonly #expireAfterMs: number;
  readonly #listeners = new Set<() => void>();
  #picture: Picture | undefined;
  #isUndecodable = false;
  #isActive = false;
  #isDecoding = false;
  #waiting: Frame | undefined;
  #expiryTimer: ReturnType<typeof setTimeout> | undefined;
  // Bumped on deactivation, so a decode that finishes afterwards is discarded.
  #generation = 0;

  constructor({
    decode = decodeBitmap,
    expireAfterMs = PICTURE_EXPIRY_MS,
  }: CameraPictureOptions = {}) {
    this.#decode = decode;
    this.#expireAfterMs = expireAfterMs;
  }

  /** The newest picture; undefined once none arrived for `expireAfterMs`. */
  get picture(): Picture | undefined {
    return this.#picture;
  }

  /** Whether the newest frame could not be decoded; cleared by the next decoded frame. */
  get isUndecodable(): boolean {
    return this.#isUndecodable;
  }

  subscribe(listener: () => void): () => void {
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  }

  setActive(isActive: boolean): void {
    if (isActive === this.#isActive) return;
    this.#isActive = isActive;
    if (isActive) return;
    this.#generation += 1;
    this.#waiting = undefined;
    this.#replace(undefined);
  }

  /** Hands over a frame; decoded later or never, depending on what comes next. */
  offer(frame: Frame): void {
    if (!this.#isActive) return;
    this.#waiting = frame;
    if (!this.#isDecoding) void this.#show();
  }

  async #show(): Promise<void> {
    const frame = this.#waiting;
    if (frame === undefined) return;
    this.#waiting = undefined;
    const generation = this.#generation;
    this.#isDecoding = true;
    let bitmap: ImageBitmap | undefined;
    try {
      bitmap = await this.#decode(frame.jpeg);
    } catch {
      // Browsers reject what they cannot decode without saying why.
      if (generation === this.#generation && !this.#isUndecodable) {
        this.#isUndecodable = true;
        this.#notify();
      }
    }
    this.#isDecoding = false;
    if (generation !== this.#generation) {
      bitmap?.close();
      return;
    }
    if (bitmap !== undefined) {
      this.#isUndecodable = false;
      this.#replace({ bitmap, seq: frame.seq, t: frame.t, jpeg: frame.jpeg });
      clearTimeout(this.#expiryTimer);
      this.#expiryTimer = setTimeout(() => this.#replace(undefined), this.#expireAfterMs);
    }
    void this.#show();
  }

  #replace(picture: Picture | undefined): void {
    const previous = this.#picture;
    if (picture === undefined) {
      clearTimeout(this.#expiryTimer);
      this.#expiryTimer = undefined;
      if (previous === undefined) return;
    }
    this.#picture = picture;
    this.#notify();
    previous?.bitmap.close();
  }

  #notify(): void {
    for (const listener of this.#listeners) listener();
  }
}
