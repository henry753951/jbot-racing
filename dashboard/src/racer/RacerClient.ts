import { decodeFrame, decodeRacer, encodeClient, WireError, WS_PATH } from "../wire";
import type { ClientMessage, Frame, Hello, State } from "../wire";

export type ConnectionState = "connecting" | "connected" | "disconnected";

/** The part of the browser `WebSocket` the client uses, so tests can supply a fake. */
export interface RacerSocket {
  binaryType: BinaryType;
  onopen: ((event: Event) => void) | null;
  onmessage: ((event: MessageEvent) => void) | null;
  onclose: ((event: CloseEvent) => void) | null;
  send(data: string): void;
  close(): void;
}

export interface RacerClientOptions {
  /** Absolute `ws:` or `wss:` URL of the racer's WebSocket. */
  url: string;
  createSocket?: (url: string) => RacerSocket;
  initialRetryDelayMs?: number;
  maxRetryDelayMs?: number;
}

/**
 * The racer sends state at 10 Hz; this long without any message means it is gone even if
 * the socket has not closed (Wi-Fi lost, robot powered off), which TCP notices minutes later.
 */
export const SILENCE_TIMEOUT_MS = 2_000;

/** The racer's WebSocket on the origin that served the page. */
export function sameOriginRacerUrl(location: Location): string {
  const url = new URL(WS_PATH, location.href);
  url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

/**
 * Connection to the racer. Keeps its hello and newest state, hands camera frames to
 * subscribers (asking for video only while there are any), reports the racer's refusals,
 * and reconnects with exponential backoff until `close()` is called.
 *
 * The racer is the authority on driving: it stops the motors when drives stop arriving or
 * this connection closes. The client only avoids sending drives it knows will be refused.
 */
export class RacerClient {
  readonly #options: Required<RacerClientOptions>;
  readonly #connectionListeners = new Set<() => void>();
  readonly #helloListeners = new Set<() => void>();
  readonly #stateListeners = new Set<() => void>();
  readonly #frameListeners = new Set<(frame: Frame) => void>();
  readonly #errorListeners = new Set<(message: string) => void>();
  #socket: RacerSocket | undefined;
  #state: ConnectionState = "disconnected";
  #hello: Hello | undefined;
  #latest: State | undefined;
  #estopSent: boolean | undefined;
  #retryDelayMs: number;
  #retryTimer: ReturnType<typeof setTimeout> | undefined;
  #silenceTimer: ReturnType<typeof setTimeout> | undefined;
  #isClosed = true;

  constructor(options: RacerClientOptions) {
    this.#options = {
      createSocket: (url) => new WebSocket(url),
      initialRetryDelayMs: 500,
      maxRetryDelayMs: 8_000,
      ...options,
    };
    this.#retryDelayMs = this.#options.initialRetryDelayMs;
  }

  get connectionState(): ConnectionState {
    return this.#state;
  }

  /** The racer's hello on this connection; undefined while not connected. */
  get hello(): Hello | undefined {
    return this.#hello;
  }

  /** The racer's newest state; undefined until the first one and while not connected. */
  get state(): State | undefined {
    return this.#latest;
  }

  /**
   * Whether the e-stop is latched as far as this client knows: the last e-stop it sent
   * until a state confirms it, the racer's state otherwise.
   */
  get isEstopped(): boolean {
    return this.#estopSent ?? this.#latest?.estopped ?? false;
  }

  connect(): void {
    if (!this.#isClosed) return;
    this.#isClosed = false;
    this.#setState("connecting");
    this.#open();
  }

  close(): void {
    this.#isClosed = true;
    clearTimeout(this.#retryTimer);
    this.#retryTimer = undefined;
    this.#socket?.close();
    this.#detachSocket();
    this.#setState("disconnected");
  }

  onConnectionStateChange(listener: () => void): () => void {
    this.#connectionListeners.add(listener);
    return () => this.#connectionListeners.delete(listener);
  }

  onHelloChange(listener: () => void): () => void {
    this.#helloListeners.add(listener);
    return () => this.#helloListeners.delete(listener);
  }

  onStateChange(listener: () => void): () => void {
    this.#stateListeners.add(listener);
    return () => this.#stateListeners.delete(listener);
  }

  /** Every request the racer refused, and every message from it that could not be read. */
  onError(listener: (message: string) => void): () => void {
    this.#errorListeners.add(listener);
    return () => this.#errorListeners.delete(listener);
  }

  /**
   * Calls `listener` with every camera frame. Video is on for this connection while
   * anyone listens, and asked for again after a reconnect.
   */
  onFrame(listener: (frame: Frame) => void): () => void {
    this.#frameListeners.add(listener);
    if (this.#frameListeners.size === 1) this.#sendNow({ type: "video", on: true });
    return () => {
      if (!this.#frameListeners.delete(listener) || this.#frameListeners.size > 0) return;
      this.#sendNow({ type: "video", on: false });
    };
  }

  /**
   * Sends `message`. Returns false without sending while not connected, and for a drive
   * or manual drive while the e-stop is latched (`isEstopped`), which the racer would refuse.
   */
  send(message: ClientMessage): boolean {
    if ((message.type === "drive" || message.type === "manual_drive") && this.isEstopped) {
      return false;
    }
    if (message.type === "estop") this.#estopSent = message.engaged;
    return this.#sendNow(message);
  }

  #sendNow(message: ClientMessage): boolean {
    if (this.#state !== "connected" || this.#socket === undefined) return false;
    this.#socket.send(encodeClient(message));
    return true;
  }

  /** Retries stay "disconnected" so the UI does not flicker while the racer is down. */
  #open(): void {
    const socket = this.#options.createSocket(this.#options.url);
    socket.binaryType = "arraybuffer";
    socket.onopen = () => this.#handleOpen();
    socket.onmessage = (event) => this.#handleMessage(event.data);
    socket.onclose = () => this.#handleClose();
    this.#socket = socket;
  }

  #handleOpen(): void {
    this.#retryDelayMs = this.#options.initialRetryDelayMs;
    this.#setState("connected");
    this.#armSilenceTimer();
    if (this.#frameListeners.size > 0) this.#sendNow({ type: "video", on: true });
  }

  #handleMessage(data: unknown): void {
    this.#armSilenceTimer();
    try {
      if (data instanceof ArrayBuffer) {
        const frame = decodeFrame(data);
        for (const listener of this.#frameListeners) listener(frame);
        return;
      }
      const message = decodeRacer(String(data));
      switch (message.type) {
        case "hello":
          this.#setHello(message);
          return;
        case "state":
          if (this.#estopSent === message.estopped) this.#estopSent = undefined;
          this.#setLatest(message);
          return;
        case "error":
          this.#reportError(message.message);
          return;
        case "run_preset":
        case "run_status":
        case "map_pose":
        case "pilot_view":
        case "wheel_calibration":
          // Runs are started and followed from the phone; this page does not show them yet.
          return;
      }
    } catch (error) {
      if (!(error instanceof WireError)) throw error;
      this.#reportError(`The racer sent a message this page cannot read: ${error.message}`);
    }
  }

  #reportError(message: string): void {
    for (const listener of this.#errorListeners) listener(message);
  }

  #armSilenceTimer(): void {
    clearTimeout(this.#silenceTimer);
    this.#silenceTimer = setTimeout(() => {
      const socket = this.#socket;
      this.#handleClose();
      socket?.close();
    }, SILENCE_TIMEOUT_MS);
  }

  #handleClose(): void {
    this.#detachSocket();
    this.#setState("disconnected");
    if (this.#isClosed) return;
    this.#retryTimer = setTimeout(() => {
      this.#retryTimer = undefined;
      this.#open();
    }, this.#retryDelayMs);
    this.#retryDelayMs = Math.min(this.#retryDelayMs * 2, this.#options.maxRetryDelayMs);
  }

  #detachSocket(): void {
    clearTimeout(this.#silenceTimer);
    this.#silenceTimer = undefined;
    this.#estopSent = undefined;
    this.#setHello(undefined);
    this.#setLatest(undefined);
    if (this.#socket === undefined) return;
    this.#socket.onopen = null;
    this.#socket.onmessage = null;
    this.#socket.onclose = null;
    this.#socket = undefined;
  }

  #setHello(hello: Hello | undefined): void {
    if (this.#hello === hello) return;
    this.#hello = hello;
    for (const listener of this.#helloListeners) listener();
  }

  #setLatest(state: State | undefined): void {
    if (this.#latest === state) return;
    this.#latest = state;
    for (const listener of this.#stateListeners) listener();
  }

  #setState(state: ConnectionState): void {
    if (this.#state === state) return;
    this.#state = state;
    for (const listener of this.#connectionListeners) listener();
  }
}
