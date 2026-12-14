import { describe, expect, it } from "vitest";

import type { ClientMessage } from "../wire";
import { engageEstop, EstopError, releaseEstop } from "./estop";

/** Records what reaches the racer, in order; refuses everything when not connected. */
function fakeRacer(isConnected = true) {
  const sent: ClientMessage[] = [];
  const send = (message: ClientMessage) => {
    if (isConnected) sent.push(message);
    return isConnected;
  };
  return { sent, send };
}

describe("engageEstop", () => {
  it("zeroes the drive before latching the e-stop", () => {
    const racer = fakeRacer();
    engageEstop(racer.send);
    expect(racer.sent).toEqual([
      { type: "drive", left: 0, right: 0 },
      { type: "estop", engaged: true },
    ]);
  });

  it("reports an e-stop that could not be sent", () => {
    expect(() => engageEstop(fakeRacer(false).send)).toThrow(EstopError);
  });
});

describe("releaseEstop", () => {
  it("clears the e-stop without driving", () => {
    const racer = fakeRacer();
    releaseEstop(racer.send);
    expect(racer.sent).toEqual([{ type: "estop", engaged: false }]);
  });
});
