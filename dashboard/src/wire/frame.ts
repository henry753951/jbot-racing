import { WireError } from "./messages";

/** Little-endian uint32 seq, then float64 t; the JPEG follows. */
export const FRAME_HEADER_BYTES = 12;

/** One camera picture, mirrored from `wire/src/jbot_racing_wire/frame.py`. */
export interface Frame {
  /** Counts frames since the camera started, so gaps show drops. */
  seq: number;
  /** The robot's Unix time in seconds when the racer received the frame. */
  t: number;
  /** The JPEG exactly as the camera encoded it; a view into the socket message. */
  jpeg: Uint8Array<ArrayBuffer>;
}

/** The frame a binary WebSocket message carries. Throws WireError when it is not one. */
export function decodeFrame(data: ArrayBuffer): Frame {
  if (data.byteLength <= FRAME_HEADER_BYTES) throw new WireError("frame shorter than its header");
  const header = new DataView(data, 0, FRAME_HEADER_BYTES);
  return {
    seq: header.getUint32(0, true),
    t: header.getFloat64(4, true),
    jpeg: new Uint8Array(data, FRAME_HEADER_BYTES),
  };
}
