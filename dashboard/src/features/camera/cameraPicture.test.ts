import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Frame } from "../../wire";
import { CameraPicture } from "./cameraPicture";

interface FakeBitmap {
  width: number;
  height: number;
  isClosed: boolean;
  close(): void;
}

/** A decoder whose decodes finish when the test says, recording what it was asked for. */
function controlledDecoder() {
  const requests: { seq: number; finish: () => void; fail: () => void }[] = [];
  const bitmaps: FakeBitmap[] = [];
  const decode = vi.fn((jpeg: Uint8Array) => {
    const seq = jpeg[0] ?? 0;
    return new Promise<ImageBitmap>((resolve, reject) => {
      requests.push({
        seq,
        finish: () => {
          const bitmap: FakeBitmap = {
            width: 640,
            height: 480,
            isClosed: false,
            close() {
              this.isClosed = true;
            },
          };
          bitmaps.push(bitmap);
          resolve(bitmap);
        },
        fail: () => reject(new DOMException("The source image could not be decoded.")),
      });
    });
  });
  return { decode, requests, bitmaps };
}

function frame(seq: number): Frame {
  return { seq, t: 1_765_000_000 + seq / 30, jpeg: new Uint8Array([seq]) };
}

describe("camera picture", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const settle = (ms = 0) => vi.advanceTimersByTimeAsync(ms);

  function setUp() {
    const decoder = controlledDecoder();
    const picture = new CameraPicture({ decode: decoder.decode, expireAfterMs: 2_000 });
    return { picture, ...decoder };
  }

  it("drops frames without decoding while inactive", () => {
    const { picture, decode } = setUp();
    picture.offer(frame(1));
    expect(decode).not.toHaveBeenCalled();
    expect(picture.picture).toBeUndefined();
  });

  it("decodes only the newest frame that waited for a decode in flight", async () => {
    const { picture, requests } = setUp();
    picture.setActive(true);
    picture.offer(frame(1));
    picture.offer(frame(2));
    picture.offer(frame(3));
    expect(requests.map((request) => request.seq)).toEqual([1]);
    requests[0]?.finish();
    await settle();
    expect(picture.picture?.seq).toBe(1);
    expect(requests.map((request) => request.seq)).toEqual([1, 3]);
  });

  it("keeps the original JPEG and closes a bitmap once a newer picture replaces it", async () => {
    const { picture, requests, bitmaps } = setUp();
    picture.setActive(true);
    for (const seq of [1, 2]) {
      picture.offer(frame(seq));
      requests.at(-1)?.finish();
      await settle();
    }
    expect([...(picture.picture?.jpeg ?? [])]).toEqual([2]);
    expect(bitmaps.map((bitmap) => bitmap.isClosed)).toEqual([true, false]);
  });

  it("releases the picture when deactivated and discards a decode that finishes later", async () => {
    const { picture, requests, bitmaps } = setUp();
    picture.setActive(true);
    picture.offer(frame(1));
    requests[0]?.finish();
    await settle();
    picture.offer(frame(2));
    picture.setActive(false);
    expect(picture.picture).toBeUndefined();
    requests[1]?.finish();
    await settle();
    expect(picture.picture).toBeUndefined();
    expect(bitmaps.every((bitmap) => bitmap.isClosed)).toBe(true);
  });

  it("drops a picture no newer frame followed", async () => {
    const { picture, requests, bitmaps } = setUp();
    const changes = vi.fn();
    picture.subscribe(changes);
    picture.setActive(true);
    picture.offer(frame(1));
    requests[0]?.finish();
    await settle(1_999);
    expect(picture.picture).toBeDefined();
    await settle(1);
    expect(picture.picture).toBeUndefined();
    expect(bitmaps[0]?.isClosed).toBe(true);
    expect(changes).toHaveBeenCalledTimes(2);
  });

  it("reports a frame it cannot decode until one decodes", async () => {
    const { picture, requests } = setUp();
    picture.setActive(true);
    picture.offer(frame(1));
    requests[0]?.fail();
    await settle();
    expect(picture.isUndecodable).toBe(true);
    picture.offer(frame(2));
    requests[1]?.finish();
    await settle();
    expect(picture.isUndecodable).toBe(false);
    expect(picture.picture?.seq).toBe(2);
  });
});
