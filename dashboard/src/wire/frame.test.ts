import { describe, expect, it } from "vitest";

import { decodeFrame, FRAME_HEADER_BYTES } from "./frame";
import { WireError } from "./messages";

describe("decodeFrame", () => {
  it("reads a frame built byte by byte", () => {
    // seq 258 as little-endian uint32, t = 1.5 as little-endian float64, then three JPEG bytes.
    const bytes = new Uint8Array([
      0x02, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xf8, 0x3f, 0xff, 0xd8, 0xd9,
    ]);
    const frame = decodeFrame(bytes.buffer);
    expect(frame.seq).toBe(258);
    expect(frame.t).toBe(1.5);
    expect([...frame.jpeg]).toEqual([0xff, 0xd8, 0xd9]);
  });

  it("keeps the full precision of a Unix time", () => {
    const data = new ArrayBuffer(FRAME_HEADER_BYTES + 1);
    new DataView(data).setUint32(0, 0xffff_ffff, true);
    new DataView(data).setFloat64(4, 1_765_700_000.123456, true);
    expect(decodeFrame(data)).toMatchObject({ seq: 0xffff_ffff, t: 1_765_700_000.123456 });
  });

  it("refuses a message with no picture after the header", () => {
    expect(() => decodeFrame(new ArrayBuffer(FRAME_HEADER_BYTES))).toThrow(WireError);
  });
});
