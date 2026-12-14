import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Frame, Hello, State } from "../wire";
import { RacerClient, sameOriginRacerUrl, SILENCE_TIMEOUT_MS } from "./RacerClient";
import type { RacerSocket } from "./RacerClient";

class FakeSocket implements RacerSocket {
  binaryType: BinaryType = "blob";
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  readonly sent: unknown[] = [];
  isClosed = false;

  constructor(readonly url: string) {}

  send(data: string): void {
    this.sent.push(JSON.parse(data));
  }

  close(): void {
    this.isClosed = true;
  }

  acceptConnection(): void {
    this.onopen?.(new Event("open"));
  }

  drop(): void {
    this.onclose?.(Object.assign(new Event("close"), { code: 1006 }) as CloseEvent);
  }

  receive(data: unknown): void {
    this.onmessage?.(new MessageEvent("message", { data }));
  }
}

const RACER_URL = "ws://racer.test/ws";

const HELLO: Hello = {
  type: "hello",
  name: "jetbot",
  camera_width: 640,
  camera_height: 480,
  camera_fps: 30,
  command_timeout_s: 0.3,
};

function state(overrides: Partial<State> = {}): State {
  return {
    type: "state",
    t: 1_765_000_000,
    left: 0,
    right: 0,
    estopped: false,
    max_duty: 0.3,
    recording: null,
    recorded_frames: 0,
    camera_fps: 30,
    ...overrides,
  };
}

function frameBytes(seq: number, jpeg: number[]): ArrayBuffer {
  const data = new ArrayBuffer(12 + jpeg.length);
  const view = new DataView(data);
  view.setUint32(0, seq, true);
  view.setFloat64(4, 1_765_000_000.5, true);
  new Uint8Array(data, 12).set(jpeg);
  return data;
}

describe("RacerClient", () => {
  let sockets: FakeSocket[];
  let client: RacerClient;

  function lastSocket(): FakeSocket {
    const socket = sockets.at(-1);
    if (socket === undefined) throw new Error("no socket was opened");
    return socket;
  }

  function connected(): FakeSocket {
    client.connect();
    const socket = lastSocket();
    socket.acceptConnection();
    socket.receive(JSON.stringify(HELLO));
    return socket;
  }

  beforeEach(() => {
    vi.useFakeTimers();
    sockets = [];
    client = new RacerClient({
      url: RACER_URL,
      initialRetryDelayMs: 100,
      maxRetryDelayMs: 400,
      createSocket: (url) => {
        const socket = new FakeSocket(url);
        sockets.push(socket);
        return socket;
      },
    });
  });

  afterEach(() => {
    client.close();
    vi.useRealTimers();
  });

  it("connects to the racer and keeps its hello and newest state", () => {
    const changes = vi.fn();
    client.onStateChange(changes);
    const socket = connected();
    socket.receive(JSON.stringify(state({ left: 0.1 })));
    socket.receive(JSON.stringify(state({ left: 0.2 })));

    expect(socket.url).toBe(RACER_URL);
    expect(socket.binaryType).toBe("arraybuffer");
    expect(client.connectionState).toBe("connected");
    expect(client.hello).toEqual(HELLO);
    expect(client.state?.left).toBe(0.2);
    expect(changes).toHaveBeenCalledTimes(2);
  });

  it("sends nothing while disconnected", () => {
    expect(client.send({ type: "drive", left: 0.2, right: 0.2 })).toBe(false);
    client.connect();
    expect(client.send({ type: "drive", left: 0.2, right: 0.2 })).toBe(false);
    expect(lastSocket().sent).toEqual([]);
  });

  it("asks for video only while someone listens for frames", () => {
    const socket = connected();
    const first = client.onFrame(vi.fn());
    const second = client.onFrame(vi.fn());
    first();
    expect(socket.sent).toEqual([{ type: "video", on: true }]);
    second();
    expect(socket.sent).toEqual([
      { type: "video", on: true },
      { type: "video", on: false },
    ]);
  });

  it("delivers decoded frames to every listener", () => {
    const socket = connected();
    const frames: Frame[] = [];
    client.onFrame((frame) => frames.push(frame));
    socket.receive(frameBytes(7, [0xff, 0xd8]));

    expect(frames).toHaveLength(1);
    expect(frames[0]?.seq).toBe(7);
    expect(frames[0]?.t).toBe(1_765_000_000.5);
    expect([...(frames[0]?.jpeg ?? [])]).toEqual([0xff, 0xd8]);
  });

  it("reports the racer's refusals and messages it cannot read", () => {
    const socket = connected();
    const errors: string[] = [];
    client.onError((message) => errors.push(message));
    socket.receive('{"type":"error","message":"label must match"}');
    socket.receive('{"type":"state"}');
    socket.receive(new ArrayBuffer(4));

    expect(errors[0]).toBe("label must match");
    expect(errors.slice(1)).toEqual([
      expect.stringContaining("cannot read") as string,
      expect.stringContaining("shorter than its header") as string,
    ]);
  });

  it("holds back drives the racer would refuse while the e-stop is latched", () => {
    const socket = connected();
    socket.receive(JSON.stringify(state()));
    client.send({ type: "estop", engaged: true });
    expect(client.isEstopped).toBe(true);
    // A state sent before the racer applied the e-stop does not undo it.
    socket.receive(JSON.stringify(state({ estopped: false })));
    expect(client.send({ type: "drive", left: 0, right: 0 })).toBe(false);
    socket.receive(JSON.stringify(state({ estopped: true })));
    expect(client.send({ type: "drive", left: 0, right: 0 })).toBe(false);

    client.send({ type: "estop", engaged: false });
    expect(client.send({ type: "drive", left: 0.1, right: 0.1 })).toBe(true);
    expect(socket.sent).toEqual([
      { type: "estop", engaged: true },
      { type: "estop", engaged: false },
      { type: "drive", left: 0.1, right: 0.1 },
    ]);
  });

  it("learns of an e-stop latched by another client from the state", () => {
    const socket = connected();
    socket.receive(JSON.stringify(state({ estopped: true })));
    expect(client.isEstopped).toBe(true);
    expect(client.send({ type: "drive", left: 0.1, right: 0.1 })).toBe(false);
  });

  it("forgets the racer when the connection drops and reconnects with backoff", () => {
    const socket = connected();
    socket.receive(JSON.stringify(state()));
    socket.drop();
    expect(client.connectionState).toBe("disconnected");
    expect(client.hello).toBeUndefined();
    expect(client.state).toBeUndefined();

    vi.advanceTimersByTime(99);
    expect(sockets).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(2);
    lastSocket().drop();
    vi.advanceTimersByTime(199);
    expect(sockets).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(3);
    lastSocket().drop();
    vi.advanceTimersByTime(400);
    lastSocket().drop();
    vi.advanceTimersByTime(400);
    expect(sockets).toHaveLength(5);
  });

  it("asks for video again after reconnecting", () => {
    connected().drop();
    client.onFrame(vi.fn());
    vi.advanceTimersByTime(100);
    lastSocket().acceptConnection();
    expect(lastSocket().sent).toEqual([{ type: "video", on: true }]);
  });

  it("gives up on a racer that went silent without closing the socket", () => {
    const socket = connected();
    vi.advanceTimersByTime(SILENCE_TIMEOUT_MS - 1);
    socket.receive(JSON.stringify(state()));
    vi.advanceTimersByTime(SILENCE_TIMEOUT_MS - 1);
    expect(client.connectionState).toBe("connected");
    vi.advanceTimersByTime(1);
    expect(client.connectionState).toBe("disconnected");
    expect(socket.isClosed).toBe(true);
    vi.advanceTimersByTime(100);
    expect(sockets).toHaveLength(2);
  });

  it("stops reconnecting once closed", () => {
    const socket = connected();
    client.close();
    expect(socket.isClosed).toBe(true);
    vi.advanceTimersByTime(10_000);
    expect(sockets).toHaveLength(1);
  });
});

describe("sameOriginRacerUrl", () => {
  it("uses the page's host and a matching scheme", () => {
    expect(sameOriginRacerUrl(new URL("http://jetbot.local:8770/") as unknown as Location)).toBe(
      "ws://jetbot.local:8770/ws",
    );
    expect(sameOriginRacerUrl(new URL("https://racer.test/app/") as unknown as Location)).toBe(
      "wss://racer.test/ws",
    );
  });
});
